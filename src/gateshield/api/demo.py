"""Strictly scoped, rate-limited demo endpoints mounted only when DEMO_MODE=true."""

import asyncio
import json
import time
from collections import deque
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from gateshield.core.config import Settings, get_settings
from gateshield.db.session import check_database_health
from gateshield.ml.recommendations import RecommendationService
from gateshield.ml.service import IntelligenceService
from gateshield.services.audit import AuditService
from gateshield.services.auth import ApiKeyService, AuthBackendUnavailableError
from gateshield.services.circuit_breaker import CircuitBreaker
from gateshield.services.load_balancer import RoundRobinLoadBalancer
from gateshield.services.rate_limit_store import RateLimitPolicyStore
from gateshield.services.redis_client import check_redis_health

router = APIRouter(prefix="/demo", tags=["demo"])
SettingsDep = Annotated[Settings, Depends(get_settings)]


class _DemoActionLimiter:
    """In-memory sliding-window limiter protecting demo key creation and AI training."""

    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = {}
        self._lock = asyncio.Lock()

    async def check_and_record(
        self,
        bucket: str,
        *,
        max_calls: int,
        window_seconds: float = 60.0,
    ) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        async with self._lock:
            q = self._buckets.setdefault(bucket, deque())
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= max_calls:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Demo {bucket} limit reached ({max_calls} per {int(window_seconds)}s).",
                )
            q.append(now)


def _get_demo_limiter(request: Request) -> _DemoActionLimiter:
    limiter: _DemoActionLimiter | None = getattr(request.app.state, "demo_limiter", None)
    if limiter is None:
        limiter = _DemoActionLimiter()
        request.app.state.demo_limiter = limiter
    return limiter


@router.get("/status")
async def demo_status(request: Request, settings: SettingsDep) -> dict[str, object]:
    """Return non-sensitive gateway status, upstreams, circuit breaker, and rate-limit rules."""
    redis_status = await check_redis_health(getattr(request.app.state, "redis_client", None))
    db_status = await check_database_health(getattr(request.app.state, "db_engine", None))
    is_ready = redis_status == "connected" and db_status == "connected"
    gateway_status = "ready" if is_ready else "degraded"

    cb: CircuitBreaker | None = getattr(request.app.state, "circuit_breaker", None)
    cb_info = (
        {"enabled": True, **cb.status_snapshot()}
        if cb is not None
        else {"enabled": False, "state": "DISABLED"}
    )

    lb: RoundRobinLoadBalancer | None = getattr(request.app.state, "load_balancer", None)
    upstreams = lb.status_snapshot() if lb is not None else []

    store: RateLimitPolicyStore | None = getattr(request.app.state, "rate_limit_store", None)
    rule = (
        store.get_default_rule()
        if store is not None
        else None
    )

    return {
        "gateway_status": gateway_status,
        "redis": redis_status,
        "database": db_status,
        "circuit_breaker": cb_info,
        "upstreams": upstreams,
        "rate_limit": {
            "enabled": settings.rate_limit_enabled,
            "default_max_requests": (
                rule.max_requests if rule else settings.rate_limit_default_requests
            ),
            "window_seconds": (
                rule.window_seconds if rule else settings.rate_limit_default_window_seconds
            ),
        },
    }


@router.post("/session", status_code=status.HTTP_201_CREATED)
async def create_demo_session(request: Request) -> dict[str, object]:
    """Issue a real API key for the demo browser tab (rate-limited, never exposes admin key)."""
    limiter = _get_demo_limiter(request)
    await limiter.check_and_record("session", max_calls=10, window_seconds=60.0)

    auth_service: ApiKeyService = request.app.state.auth_service
    try:
        record, raw_key = await auth_service.create_client("demo-visitor")
    except AuthBackendUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    return {
        "client_id": record.client_id,
        "name": record.name,
        "key_prefix": record.key_prefix,
        "api_key": raw_key,
    }


@router.get("/activity")
async def demo_activity(
    request: Request,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> dict[str, object]:
    """Return recent sanitized request audit entries and aggregate counters."""
    audit_service: AuditService = request.app.state.audit_service
    rows = await audit_service.list_logs(limit=limit)
    summary = await audit_service.get_analytics_summary()
    return {
        "summary": summary,
        "recent": [
            {
                "id": row.id,
                "request_id": row.request_id,
                "method": row.method,
                "path": row.path,
                "upstream_service": row.upstream_service,
                "status_code": row.status_code,
                "latency_ms": row.latency_ms,
                "rate_limit_decision": row.rate_limit_decision,
                "circuit_breaker_state": row.circuit_breaker_state,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ],
    }


@router.post("/ai/train")
async def demo_ai_train(request: Request) -> dict[str, object]:
    """Trigger Isolation Forest training on recent audit logs (rate-limited)."""
    limiter = _get_demo_limiter(request)
    await limiter.check_and_record("ai_train", max_calls=3, window_seconds=60.0)

    svc: IntelligenceService | None = getattr(request.app.state, "intelligence_service", None)
    if svc is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI intelligence layer is disabled.",
        )
    try:
        return await svc.train_from_audit_logs(limit=2000)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post("/ai/detect")
async def demo_ai_detect(request: Request) -> dict[str, object]:
    """Run anomaly detection and generate pending recommendations (no auto-approve)."""
    limiter = _get_demo_limiter(request)
    await limiter.check_and_record("ai_detect", max_calls=6, window_seconds=60.0)

    intel: IntelligenceService | None = getattr(request.app.state, "intelligence_service", None)
    recs: RecommendationService | None = getattr(
        request.app.state,
        "recommendation_service",
        None,
    )
    if intel is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI intelligence layer is disabled.",
        )
    try:
        result = await intel.detect_anomalies(limit=2000, persist=True)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    generated = await recs.generate_from_anomalies(limit=20) if recs is not None else []
    return {
        **result,
        "recommendations_created": len(generated),
    }


@router.get("/ai/overview")
async def demo_ai_overview(request: Request) -> dict[str, object]:
    """Read-only view of AI model state, recent anomalies, and pending recommendations."""
    intel: IntelligenceService | None = getattr(request.app.state, "intelligence_service", None)
    recs: RecommendationService | None = getattr(
        request.app.state,
        "recommendation_service",
        None,
    )
    if intel is None:
        return {
            "enabled": False,
            "is_trained": False,
            "anomalies": [],
            "pending_recommendations": [],
        }

    anomalies = await intel.list_anomalies(limit=10)
    pending = (
        await recs.list_recommendations(status_filter="pending", limit=10)
        if recs is not None
        else []
    )
    return {
        "enabled": True,
        "is_trained": intel.is_trained,
        "anomalies": [
            {
                "id": item.id,
                "window_start": item.window_start.isoformat(),
                "client_id": item.client_id,
                "anomaly_score": item.anomaly_score,
                "request_count": item.request_count,
                "error_rate": item.error_rate,
                "reasons": json.loads(item.reasons_json or "[]"),
            }
            for item in anomalies
        ],
        "pending_recommendations": [
            {
                "id": rec.id,
                "client_id": rec.client_id,
                "route_pattern": rec.route_pattern,
                "current_max_requests": rec.current_max_requests,
                "recommended_max_requests": rec.recommended_max_requests,
                "window_seconds": rec.window_seconds,
                "rationale": rec.rationale,
                "status": rec.status,
            }
            for rec in pending
        ],
    }
