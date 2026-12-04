"""Protected administrative endpoints for managing API clients and keys."""

import hmac
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field

from gateshield.core.config import Settings, get_settings
from gateshield.services.auth import ApiClientRecord, ApiKeyService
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
    record, raw_key = auth_service.create_client(payload.name)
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
    return [ClientSummary.from_record(rec) for rec in auth_service.list_clients()]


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
    record = auth_service.revoke_client(client_id)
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
