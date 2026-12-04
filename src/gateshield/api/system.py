"""System health and version endpoints."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from gateshield.core.config import Settings, get_settings
from gateshield.db.session import check_database_health
from gateshield.services.redis_client import check_redis_health

router = APIRouter(tags=["system"])
SettingsDep = Annotated[Settings, Depends(get_settings)]


@router.get("/health")
async def health_check(settings: SettingsDep) -> dict[str, str]:
    """Return gateway liveness status."""
    return {
        "status": "healthy",
        "service": settings.app_name,
        "environment": settings.app_env,
        "timestamp": datetime.now(UTC).isoformat(),
    }


@router.get("/health/ready")
async def readiness_check(
    request: Request,
    response: Response,
    settings: SettingsDep,
) -> dict[str, str]:
    """Return gateway readiness including Redis and database connectivity."""
    redis_client = getattr(request.app.state, "redis_client", None)
    db_engine = getattr(request.app.state, "db_engine", None)
    redis_status = await check_redis_health(redis_client)
    db_status = await check_database_health(db_engine)
    is_ready = redis_status == "connected" and db_status == "connected"
    if not is_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {
        "status": "ready" if is_ready else "degraded",
        "service": settings.app_name,
        "redis": redis_status,
        "database": db_status,
        "timestamp": datetime.now(UTC).isoformat(),
    }


@router.get("/version")
async def version_info(settings: SettingsDep) -> dict[str, str]:
    """Return gateway version and runtime environment."""
    return {
        "service": settings.app_name,
        "version": settings.app_version,
        "environment": settings.app_env,
    }
