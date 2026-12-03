"""System health and version endpoints."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends

from gateshield.core.config import Settings, get_settings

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


@router.get("/version")
async def version_info(settings: SettingsDep) -> dict[str, str]:
    """Return gateway version and runtime environment."""
    return {
        "service": settings.app_name,
        "version": settings.app_version,
        "environment": settings.app_env,
    }
