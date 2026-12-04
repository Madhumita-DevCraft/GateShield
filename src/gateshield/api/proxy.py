"""Reverse proxy endpoints forwarding `/proxy/*` with distributed rate limiting."""

import time
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from redis.asyncio import Redis

from gateshield.core.config import Settings, get_settings
from gateshield.services.audit import AuditService
from gateshield.services.auth import ApiKeyService, AuthBackendUnavailableError
from gateshield.services.circuit_breaker import CircuitBreaker
from gateshield.services.load_balancer import RoundRobinLoadBalancer
from gateshield.services.metrics import GatewayMetrics
from gateshield.services.proxy import ReverseProxyService
from gateshield.services.rate_limit_store import RateLimitPolicyStore
from gateshield.services.rate_limiter import RateLimitRule, SlidingWindowRateLimiter

router = APIRouter(tags=["proxy"])

PROXY_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"]


def _extract_raw_api_key(request: Request) -> str | None:
    """Extract API key from X-API-Key or Authorization Bearer header."""
    api_key = request.headers.get("X-API-Key")
    if api_key:
        return api_key.strip()
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return None


async def _authenticate_request(request: Request, settings: Settings) -> str:
    """Authenticate caller when auth_required=True and return client_id."""
    if not settings.auth_required:
        header_id = request.headers.get("X-Client-ID") or request.headers.get("X-API-Key")
        if header_id:
            return header_id.strip()
        if request.client and request.client.host:
            return request.client.host
        return "anonymous"

    auth_service: ApiKeyService | None = getattr(request.app.state, "auth_service", None)
    raw_key = _extract_raw_api_key(request)
    if auth_service is None or not raw_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key.",
        )

    try:
        record = await auth_service.verify_key(raw_key)
    except AuthBackendUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service temporarily unavailable.",
        ) from exc

    if record is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key.",
        )
    request.state.client_id = record.client_id
    return record.client_id


def _build_rate_limiter(
    redis_client: Redis,
    settings: Settings,
    policy_store: RateLimitPolicyStore | None = None,
) -> SlidingWindowRateLimiter:
    if policy_store is not None:
        default_rule = policy_store.get_default_rule()
        route_rules = policy_store.get_route_rules()
    else:
        default_rule = RateLimitRule(
            max_requests=settings.rate_limit_default_requests,
            window_seconds=settings.rate_limit_default_window_seconds,
        )
        route_rules = {
            route: RateLimitRule(
                max_requests=cfg["max_requests"],
                window_seconds=cfg["window_seconds"],
            )
            for route, cfg in settings.rate_limit_routes.items()
        }
    return SlidingWindowRateLimiter(
        redis_client=redis_client,
        default_rule=default_rule,
        route_rules=route_rules,
        fail_policy=settings.rate_limit_fail_policy,
        max_retries=settings.rate_limit_redis_retries,
        retry_delay_seconds=settings.rate_limit_retry_delay_seconds,
    )


def get_proxy_service(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> ReverseProxyService:
    """Resolve the shared HTTPX client from app state and build ReverseProxyService."""
    http_client: httpx.AsyncClient | None = getattr(request.app.state, "http_client", None)
    if http_client is None:
        http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(settings.upstream_timeout_seconds),
            limits=httpx.Limits(
                max_connections=settings.proxy_max_connections,
                max_keepalive_connections=settings.proxy_max_keepalive_connections,
            ),
        )
        request.app.state.http_client = http_client
    load_balancer: RoundRobinLoadBalancer | None = getattr(
        request.app.state,
        "load_balancer",
        None,
    )
    circuit_breaker: CircuitBreaker | None = getattr(
        request.app.state,
        "circuit_breaker",
        None,
    )
    return ReverseProxyService(
        http_client=http_client,
        upstream_base_url=settings.upstream_base_url,
        load_balancer=load_balancer,
        circuit_breaker=circuit_breaker,
    )


ProxyServiceDep = Annotated[ReverseProxyService, Depends(get_proxy_service)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


async def _handle_proxy_request(
    upstream_path: str,
    request: Request,
    proxy: ReverseProxyService,
    settings: Settings,
) -> Response:
    start_time = time.perf_counter()
    request_id = getattr(request.state, "request_id", None) or "unknown"
    client_id: str | None = None
    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    rate_limit_decision = "skipped"
    circuit_breaker: CircuitBreaker | None = getattr(request.app.state, "circuit_breaker", None)
    circuit_breaker_state = (
        circuit_breaker.state.value if circuit_breaker is not None else "DISABLED"
    )

    try:
        client_id = await _authenticate_request(request, settings)
        rate_headers: dict[str, str] = {}
        redis_client: Redis | None = getattr(request.app.state, "redis_client", None)
        policy_store: RateLimitPolicyStore | None = getattr(
            request.app.state,
            "rate_limit_store",
            None,
        )

        if settings.rate_limit_enabled and redis_client is not None:
            limiter = _build_rate_limiter(redis_client, settings, policy_store=policy_store)
            result = await limiter.check(
                client_id=client_id,
                route=request.url.path,
            )
            rate_headers = result.to_headers()
            if result.allowed:
                rate_limit_decision = "degraded_allow" if result.degraded else "allowed"
            else:
                rate_limit_decision = "degraded_deny" if result.degraded else "denied"
                if result.degraded:
                    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
                    return JSONResponse(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        headers=rate_headers,
                        content={
                            "error": {
                                "code": "rate_limiter_unavailable",
                                "message": (
                                    "Rate limiter unavailable; rejected by fail-closed policy."
                                ),
                                "status_code": status.HTTP_503_SERVICE_UNAVAILABLE,
                                "request_id": request_id,
                            }
                        },
                    )
                status_code = status.HTTP_429_TOO_MANY_REQUESTS
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    headers=rate_headers,
                    content={
                        "error": {
                            "code": "rate_limit_exceeded",
                            "message": "Rate limit exceeded. Try again later.",
                            "status_code": status.HTTP_429_TOO_MANY_REQUESTS,
                            "request_id": request_id,
                        }
                    },
                )
        else:
            rate_limit_decision = "disabled"

        upstream_response = await proxy.forward(request, upstream_path)
        status_code = upstream_response.status_code
        circuit_breaker_state = (
            circuit_breaker.state.value if circuit_breaker is not None else "DISABLED"
        )
        for key, value in rate_headers.items():
            upstream_response.headers[key] = value
        return upstream_response
    except HTTPException as exc:
        status_code = exc.status_code
        circuit_breaker_state = (
            circuit_breaker.state.value if circuit_breaker is not None else "DISABLED"
        )
        raise
    finally:
        elapsed_seconds = time.perf_counter() - start_time
        latency_ms = round(elapsed_seconds * 1000.0, 3)
        upstream_service: str | None = getattr(request.state, "upstream_service", None)

        metrics: GatewayMetrics | None = getattr(request.app.state, "metrics", None)
        if metrics is not None:
            metrics.record_request(
                method=request.method,
                route=request.url.path,
                status_code=status_code,
                duration_seconds=elapsed_seconds,
                rate_limit_decision=rate_limit_decision,
                circuit_breaker_state=circuit_breaker_state,
            )
            if status_code == status.HTTP_504_GATEWAY_TIMEOUT:
                metrics.record_upstream_error("timeout")
            elif status_code == status.HTTP_502_BAD_GATEWAY:
                metrics.record_upstream_error("unavailable")
            elif status_code >= status.HTTP_500_INTERNAL_SERVER_ERROR and upstream_service:
                metrics.record_upstream_error("http_5xx")

        audit_service: AuditService | None = getattr(request.app.state, "audit_service", None)
        if audit_service is not None:
            await audit_service.record_request(
                request_id=request_id,
                client_id=client_id,
                method=request.method,
                path=request.url.path,
                upstream_service=upstream_service,
                status_code=status_code,
                latency_ms=latency_ms,
                rate_limit_decision=rate_limit_decision,
                circuit_breaker_state=circuit_breaker_state,
            )


@router.api_route("/proxy", methods=PROXY_METHODS)
async def proxy_root(
    request: Request,
    proxy: ProxyServiceDep,
    settings: SettingsDep,
) -> Response:
    """Forward `/proxy` to the upstream root path."""
    return await _handle_proxy_request("", request, proxy, settings)


@router.api_route("/proxy/{path:path}", methods=PROXY_METHODS)
async def proxy_path(
    path: str,
    request: Request,
    proxy: ProxyServiceDep,
    settings: SettingsDep,
) -> Response:
    """Forward `/proxy/{path}` to the upstream service."""
    return await _handle_proxy_request(path, request, proxy, settings)
