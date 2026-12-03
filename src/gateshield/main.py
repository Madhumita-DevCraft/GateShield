"""FastAPI application factory for GateShield."""

from fastapi import FastAPI

from gateshield.api.system import router as system_router
from gateshield.core.config import Settings, get_settings
from gateshield.core.exceptions import register_exception_handlers
from gateshield.core.logging import configure_logging
from gateshield.middleware.request_id import RequestIDMiddleware


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build and configure the GateShield FastAPI application."""
    active_settings = settings or get_settings()
    configure_logging(active_settings.log_level)

    application = FastAPI(
        title=active_settings.app_name,
        version=active_settings.app_version,
        debug=active_settings.debug,
        description="Smart API Gateway & AI-Powered Traffic Intelligence Platform",
    )

    if settings is not None:
        application.dependency_overrides[get_settings] = lambda: active_settings

    application.add_middleware(RequestIDMiddleware)
    register_exception_handlers(application)
    application.include_router(system_router)

    return application


app = create_app()
