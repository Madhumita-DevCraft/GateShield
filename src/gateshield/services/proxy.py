"""Async reverse proxy service built on HTTPX connection pooling."""

import logging
from collections.abc import Mapping

import httpx
from fastapi import HTTPException, Request, Response, status

from gateshield.services.circuit_breaker import CircuitBreaker, CircuitBreakerOpenError
from gateshield.services.load_balancer import NoHealthyUpstreamError, RoundRobinLoadBalancer

logger = logging.getLogger("gateshield.proxy")

HOP_BY_HOP_HEADERS: frozenset[str] = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailers",
        "transfer-encoding",
        "upgrade",
        "host",
        "content-length",
    }
)

SENSITIVE_REQUEST_HEADERS: frozenset[str] = frozenset(
    {
        "x-api-key",
        "authorization",
        "cookie",
    }
)


def filter_request_headers(
    headers: Mapping[str, str],
    request_id: str | None = None,
) -> dict[str, str]:
    """Strip hop-by-hop and sensitive gateway headers before forwarding upstream."""
    blocked = HOP_BY_HOP_HEADERS | SENSITIVE_REQUEST_HEADERS
    forwarded = {
        key: value
        for key, value in headers.items()
        if key.lower() not in blocked
    }
    if request_id:
        forwarded["X-Request-ID"] = request_id
    return forwarded


def filter_response_headers(headers: Mapping[str, str]) -> dict[str, str]:
    """Strip hop-by-hop headers from the upstream response."""
    return {
        key: value
        for key, value in headers.items()
        if key.lower() not in HOP_BY_HOP_HEADERS
    }


class ReverseProxyService:
    """Forwards incoming HTTP requests to healthy upstreams using a shared HTTPX client."""

    def __init__(
        self,
        http_client: httpx.AsyncClient,
        upstream_base_url: str | None = None,
        load_balancer: RoundRobinLoadBalancer | None = None,
        circuit_breaker: CircuitBreaker | None = None,
    ) -> None:
        self.http_client = http_client
        self.load_balancer = load_balancer
        self.circuit_breaker = circuit_breaker
        if load_balancer is None:
            if not upstream_base_url:
                raise ValueError("Either upstream_base_url or load_balancer must be provided.")
            self.upstream_base_url = upstream_base_url.rstrip("/")
        else:
            self.upstream_base_url = ""

    @staticmethod
    def build_target_url(base_url: str, upstream_path: str) -> str:
        """Build the full upstream URL for a given base URL and path."""
        base = base_url.rstrip("/")
        cleaned = upstream_path.lstrip("/")
        return f"{base}/{cleaned}" if cleaned else f"{base}/"

    async def _select_base_url(self) -> str:
        if self.load_balancer is None:
            return self.upstream_base_url
        try:
            instance = await self.load_balancer.select_upstream()
            return instance.url
        except NoHealthyUpstreamError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="No healthy upstream instances available.",
            ) from exc

    async def forward(self, request: Request, upstream_path: str) -> Response:
        """Forward an incoming FastAPI request to a healthy upstream instance."""
        request_id: str | None = getattr(request.state, "request_id", None)

        if self.circuit_breaker is not None:
            try:
                await self.circuit_breaker.acquire()
            except CircuitBreakerOpenError as exc:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Circuit breaker is OPEN; upstream calls are temporarily paused.",
                ) from exc

        try:
            base_url = await self._select_base_url()
        except HTTPException:
            if self.circuit_breaker is not None:
                await self.circuit_breaker.record_failure()
            raise

        request.state.upstream_service = base_url
        target_url = self.build_target_url(base_url, upstream_path)
        forwarded_headers = filter_request_headers(request.headers, request_id=request_id)
        body = await request.body()

        logger.info(
            "proxy.routed",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": target_url,
            },
        )

        try:
            upstream_response = await self.http_client.request(
                method=request.method,
                url=target_url,
                params=request.query_params,
                headers=forwarded_headers,
                content=body,
            )
        except httpx.TimeoutException as exc:
            if self.load_balancer is not None:
                self.load_balancer.mark_unhealthy(base_url)
            if self.circuit_breaker is not None:
                await self.circuit_breaker.record_failure()
            logger.warning(
                "proxy.upstream_timeout",
                extra={"request_id": request_id, "path": target_url},
            )
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="Upstream service timed out.",
            ) from exc
        except httpx.RequestError as exc:
            if self.load_balancer is not None:
                self.load_balancer.mark_unhealthy(base_url)
            if self.circuit_breaker is not None:
                await self.circuit_breaker.record_failure()
            logger.warning(
                "proxy.upstream_unavailable",
                extra={"request_id": request_id, "path": target_url},
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Upstream service is unavailable.",
            ) from exc

        if self.circuit_breaker is not None:
            if upstream_response.status_code >= 500:
                await self.circuit_breaker.record_failure()
            else:
                await self.circuit_breaker.record_success()

        response_headers = filter_response_headers(upstream_response.headers)
        return Response(
            content=upstream_response.content,
            status_code=upstream_response.status_code,
            headers=response_headers,
            media_type=upstream_response.headers.get("content-type"),
        )
