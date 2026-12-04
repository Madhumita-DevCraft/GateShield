"""Protected administrative endpoints for managing API clients and keys."""

import hmac
import json
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, Field

from gateshield.core.config import Settings, get_settings
from gateshield.db.models import AnomalyEvent, PolicyRecommendation, RequestAuditLog
from gateshield.ml.assistant import MonitoringAssistantService
from gateshield.ml.recommendations import RecommendationService
from gateshield.ml.service import IntelligenceService
from gateshield.services.audit import AuditService
from gateshield.services.auth import (
    ApiClientRecord,
    ApiKeyService,
    AuthBackendUnavailableError,
)
from gateshield.services.circuit_breaker import CircuitBreaker
from gateshield.services.load_balancer import RoundRobinLoadBalancer

router = APIRouter(prefix="/admin", tags=["admin"])


class CreateClientRequest(BaseModel):
    """Payload to register a new API client."""

    name: str = Field(min_length=2, max_length=80)


class ClientSummary(BaseModel):
    """Public client metadata; never exposes key hashes or plaintext keys."""

    client_id: str
    name: str
    key_prefix: str
    is_active: bool
    created_at: datetime
    revoked_at: datetime | None = None

    @classmethod
    def from_record(cls, record: ApiClientRecord) -> "ClientSummary":
        return cls(
            client_id=record.client_id,
            name=record.name,
            key_prefix=record.key_prefix,
            is_active=record.is_active,
            created_at=record.created_at,
            revoked_at=record.revoked_at,
        )


class CreateClientResponse(ClientSummary):
    """Response returned once upon client creation with the plaintext API key."""

    api_key: str


def require_admin_key(
    settings: Annotated[Settings, Depends(get_settings)],
    x_admin_key: Annotated[str | None, Header(alias="X-Admin-Key")] = None,
) -> None:
    """Validate the X-Admin-Key header in constant time."""
    if not settings.admin_api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Admin API is not configured.",
        )
    if not x_admin_key or not hmac.compare_digest(x_admin_key, settings.admin_api_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing admin credentials.",
        )


def get_auth_service(request: Request) -> ApiKeyService:
    """Retrieve the ApiKeyService from application state."""
    return request.app.state.auth_service


AdminGuard = Depends(require_admin_key)
AuthServiceDep = Annotated[ApiKeyService, Depends(get_auth_service)]


@router.post(
    "/clients",
    response_model=CreateClientResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[AdminGuard],
)
async def create_client(
    payload: CreateClientRequest,
    auth_service: AuthServiceDep,
) -> CreateClientResponse:
    """Create an API client and return its plaintext API key once."""
    try:
        record, raw_key = await auth_service.create_client(payload.name)
    except AuthBackendUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    return CreateClientResponse(
        client_id=record.client_id,
        name=record.name,
        key_prefix=record.key_prefix,
        is_active=record.is_active,
        created_at=record.created_at,
        revoked_at=record.revoked_at,
        api_key=raw_key,
    )


@router.get(
    "/clients",
    response_model=list[ClientSummary],
    dependencies=[AdminGuard],
)
async def list_clients(auth_service: AuthServiceDep) -> list[ClientSummary]:
    """List all registered API clients without exposing secrets."""
    try:
        records = await auth_service.list_clients()
    except AuthBackendUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    return [ClientSummary.from_record(rec) for rec in records]


@router.post(
    "/clients/{client_id}/revoke",
    response_model=ClientSummary,
    dependencies=[AdminGuard],
)
async def revoke_client(
    client_id: str,
    auth_service: AuthServiceDep,
) -> ClientSummary:
    """Revoke an API client's key immediately."""
    try:
        record = await auth_service.revoke_client(client_id)
    except AuthBackendUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Client not found.",
        )
    return ClientSummary.from_record(record)


@router.get(
    "/upstreams",
    dependencies=[AdminGuard],
)
async def list_upstreams(request: Request) -> list[dict[str, object]]:
    """Return current health status of all configured upstream instances."""
    lb: RoundRobinLoadBalancer | None = getattr(request.app.state, "load_balancer", None)
    if lb is None:
        return []
    return lb.status_snapshot()


@router.get(
    "/circuit-breaker",
    dependencies=[AdminGuard],
)
async def circuit_breaker_status(request: Request) -> dict[str, object]:
    """Return current circuit-breaker state and failure counters."""
    cb: CircuitBreaker | None = getattr(request.app.state, "circuit_breaker", None)
    if cb is None:
        return {"enabled": False}
    return {"enabled": True, **cb.status_snapshot()}


class AuditLogSummary(BaseModel):
    """Serialized audit log entry for administrative inspection."""

    id: int
    request_id: str
    client_id: str | None = None
    method: str
    path: str
    upstream_service: str | None = None
    status_code: int
    latency_ms: float
    rate_limit_decision: str
    circuit_breaker_state: str
    created_at: datetime

    @classmethod
    def from_model(cls, row: RequestAuditLog) -> "AuditLogSummary":
        return cls(
            id=row.id,
            request_id=row.request_id,
            client_id=row.client_id,
            method=row.method,
            path=row.path,
            upstream_service=row.upstream_service,
            status_code=row.status_code,
            latency_ms=row.latency_ms,
            rate_limit_decision=row.rate_limit_decision,
            circuit_breaker_state=row.circuit_breaker_state,
            created_at=row.created_at,
        )


def get_audit_service(request: Request) -> AuditService:
    """Retrieve the AuditService from application state."""
    return request.app.state.audit_service


AuditServiceDep = Annotated[AuditService, Depends(get_audit_service)]


@router.get(
    "/audit-logs",
    response_model=list[AuditLogSummary],
    dependencies=[AdminGuard],
)
async def list_audit_logs(
    audit_service: AuditServiceDep,
    client_id: str | None = None,
    status_code: int | None = None,
    path: str | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[AuditLogSummary]:
    """Query recent gateway request audit logs with optional filters."""
    rows = await audit_service.list_logs(
        client_id=client_id,
        status_code=status_code,
        path=path,
        limit=limit,
        offset=offset,
    )
    return [AuditLogSummary.from_model(row) for row in rows]


@router.get(
    "/analytics/summary",
    dependencies=[AdminGuard],
)
async def analytics_summary(audit_service: AuditServiceDep) -> dict[str, object]:
    """Return aggregate traffic, error-rate, and latency analytics."""
    return await audit_service.get_analytics_summary()


class AnomalyEventSummary(BaseModel):
    """Serialized persisted traffic anomaly event."""

    id: int
    window_start: datetime
    client_id: str
    anomaly_score: float
    request_count: int
    error_rate: float
    rate_limited_ratio: float
    avg_latency_ms: float
    p95_latency_ms: float
    unique_paths: int
    reasons: list[str]
    detected_at: datetime

    @classmethod
    def from_model(cls, row: AnomalyEvent) -> "AnomalyEventSummary":
        return cls(
            id=row.id,
            window_start=row.window_start,
            client_id=row.client_id,
            anomaly_score=row.anomaly_score,
            request_count=row.request_count,
            error_rate=row.error_rate,
            rate_limited_ratio=row.rate_limited_ratio,
            avg_latency_ms=row.avg_latency_ms,
            p95_latency_ms=row.p95_latency_ms,
            unique_paths=row.unique_paths,
            reasons=json.loads(row.reasons_json or "[]"),
            detected_at=row.detected_at,
        )


def get_intelligence_service(request: Request) -> IntelligenceService:
    """Retrieve the IntelligenceService from application state or fail 503 if disabled."""
    svc: IntelligenceService | None = getattr(request.app.state, "intelligence_service", None)
    if svc is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI intelligence layer is disabled.",
        )
    return svc


IntelligenceServiceDep = Annotated[IntelligenceService, Depends(get_intelligence_service)]


@router.post(
    "/ai/train",
    dependencies=[AdminGuard],
)
async def train_anomaly_model(
    intelligence_service: IntelligenceServiceDep,
    window_seconds: Annotated[int | None, Query(ge=10, le=3600)] = None,
    limit: Annotated[int, Query(ge=10, le=10000)] = 5000,
) -> dict[str, object]:
    """Train the isolated Isolation Forest model from historical audit logs."""
    try:
        return await intelligence_service.train_from_audit_logs(
            window_seconds=window_seconds,
            limit=limit,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post(
    "/ai/detect",
    dependencies=[AdminGuard],
)
async def detect_traffic_anomalies(
    intelligence_service: IntelligenceServiceDep,
    window_seconds: Annotated[int | None, Query(ge=10, le=3600)] = None,
    limit: Annotated[int, Query(ge=10, le=10000)] = 2000,
    persist: bool = True,
) -> dict[str, object]:
    """Score recent traffic windows and persist flagged anomaly events."""
    try:
        return await intelligence_service.detect_anomalies(
            window_seconds=window_seconds,
            limit=limit,
            persist=persist,
        )
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.get(
    "/ai/anomalies",
    response_model=list[AnomalyEventSummary],
    dependencies=[AdminGuard],
)
async def list_traffic_anomalies(
    intelligence_service: IntelligenceServiceDep,
    client_id: str | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[AnomalyEventSummary]:
    """List persisted ML-detected traffic anomalies."""
    rows = await intelligence_service.list_anomalies(
        client_id=client_id,
        limit=limit,
        offset=offset,
    )
    return [AnomalyEventSummary.from_model(row) for row in rows]


class PolicyRecommendationSummary(BaseModel):
    """Serialized human-in-the-loop rate-limit recommendation."""

    id: int
    anomaly_event_id: int | None = None
    client_id: str
    route_pattern: str
    current_max_requests: int
    recommended_max_requests: int
    window_seconds: int
    rationale: str
    status: str
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    created_at: datetime

    @classmethod
    def from_model(cls, row: PolicyRecommendation) -> "PolicyRecommendationSummary":
        return cls(
            id=row.id,
            anomaly_event_id=row.anomaly_event_id,
            client_id=row.client_id,
            route_pattern=row.route_pattern,
            current_max_requests=row.current_max_requests,
            recommended_max_requests=row.recommended_max_requests,
            window_seconds=row.window_seconds,
            rationale=row.rationale,
            status=row.status,
            reviewed_by=row.reviewed_by,
            reviewed_at=row.reviewed_at,
            created_at=row.created_at,
        )


class RecommendationReviewRequest(BaseModel):
    """Optional reviewer metadata for approving or rejecting a recommendation."""

    reviewed_by: str = Field(default="admin", min_length=1, max_length=120)


def get_recommendation_service(request: Request) -> RecommendationService:
    """Retrieve the RecommendationService from application state or fail 503."""
    svc: RecommendationService | None = getattr(
        request.app.state,
        "recommendation_service",
        None,
    )
    if svc is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI recommendation service is disabled.",
        )
    return svc


RecommendationServiceDep = Annotated[
    RecommendationService,
    Depends(get_recommendation_service),
]


@router.post(
    "/ai/recommendations/generate",
    response_model=list[PolicyRecommendationSummary],
    dependencies=[AdminGuard],
)
async def generate_recommendations(
    recommendation_service: RecommendationServiceDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[PolicyRecommendationSummary]:
    """Generate pending rate-limit recommendations from recent anomaly events."""
    rows = await recommendation_service.generate_from_anomalies(limit=limit)
    return [PolicyRecommendationSummary.from_model(row) for row in rows]


@router.get(
    "/ai/recommendations",
    response_model=list[PolicyRecommendationSummary],
    dependencies=[AdminGuard],
)
async def list_recommendations(
    recommendation_service: RecommendationServiceDep,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[PolicyRecommendationSummary]:
    """List pending, approved, or rejected rate-limit recommendations."""
    rows = await recommendation_service.list_recommendations(
        status_filter=status_filter,
        limit=limit,
        offset=offset,
    )
    return [PolicyRecommendationSummary.from_model(row) for row in rows]


@router.post(
    "/ai/recommendations/{recommendation_id}/approve",
    response_model=PolicyRecommendationSummary,
    dependencies=[AdminGuard],
)
async def approve_recommendation(
    recommendation_id: int,
    recommendation_service: RecommendationServiceDep,
    payload: RecommendationReviewRequest | None = None,
) -> PolicyRecommendationSummary:
    """Approve a pending recommendation and apply the new rate limit."""
    reviewer = payload.reviewed_by if payload is not None else "admin"
    try:
        row = await recommendation_service.approve_recommendation(
            recommendation_id,
            reviewed_by=reviewer,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recommendation not found.",
        )
    return PolicyRecommendationSummary.from_model(row)


@router.post(
    "/ai/recommendations/{recommendation_id}/reject",
    response_model=PolicyRecommendationSummary,
    dependencies=[AdminGuard],
)
async def reject_recommendation(
    recommendation_id: int,
    recommendation_service: RecommendationServiceDep,
    payload: RecommendationReviewRequest | None = None,
) -> PolicyRecommendationSummary:
    """Reject a pending recommendation without modifying active rate limits."""
    reviewer = payload.reviewed_by if payload is not None else "admin"
    try:
        row = await recommendation_service.reject_recommendation(
            recommendation_id,
            reviewed_by=reviewer,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recommendation not found.",
        )
    return PolicyRecommendationSummary.from_model(row)


class AssistantQueryRequest(BaseModel):
    """Natural-language operational question for the read-only monitoring assistant."""

    question: str = Field(min_length=3, max_length=500)


def get_assistant_service(request: Request) -> MonitoringAssistantService:
    """Retrieve MonitoringAssistantService from application state or fail 503."""
    svc: MonitoringAssistantService | None = getattr(
        request.app.state,
        "assistant_service",
        None,
    )
    if svc is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI monitoring assistant is disabled.",
        )
    return svc


AssistantServiceDep = Annotated[
    MonitoringAssistantService,
    Depends(get_assistant_service),
]


@router.post(
    "/ai/assistant/query",
    dependencies=[AdminGuard],
)
async def query_monitoring_assistant(
    payload: AssistantQueryRequest,
    assistant_service: AssistantServiceDep,
) -> dict[str, object]:
    """Answer an operational question strictly read-only from live telemetry."""
    return await assistant_service.answer_question(payload.question)
