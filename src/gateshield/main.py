"""FastAPI application factory for GateShield."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from gateshield.api.proxy import router as proxy_router
from gateshield.api.system import router as system_router
from gateshield.core.config import Settings, get_settings
from gateshield.core.exceptions import register_exception_handlers
from gateshield.core.logging import configure_logging
from gateshield.middleware.request_id import RequestIDMiddleware


def create_app(
    settings: Settings | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> FastAPI:
    """Build and configure the GateShield FastAPI application."""
    active_settings = settings or get_settings()
    configure_logging(active_settings.log_level)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        owns_client = http_client is None
        client = http_client or httpx.AsyncClient(
            timeout=httpx.Timeout(active_settings.upstream_timeout_seconds),
            limits=httpx.Limits(
                max_connections=active_settings.proxy_max_connections,
                max_keepalive_connections=active_settings.proxy_max_keepalive_connections,
            ),
        )
        application.state.http_client = client
        try:
            yield
        finally:
            if owns_client:
                await client.aclose()

    application = FastAPI(
        title=active_settings.app_name,
        version=active_settings.app_version,
        debug=active_settings.debug,
        description="Smart API Gateway & AI-Powered Traffic Intelligence Platform",
        lifespan=lifespan,
    )

    if settings is not None:
        application.dependency_overrides[get_settings] = lambda: active_settings
    if http_client is not None:
        application.state.http_client = http_client

    application.add_middleware(RequestIDMiddleware)
    register_exception_handlers(application)
    application.include_router(system_router)
    application.include_router(proxy_router)

    return application


app = create_app()
