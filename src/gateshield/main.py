"""FastAPI application factory for GateShield."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from redis.asyncio import Redis

from gateshield.api.admin import router as admin_router
from gateshield.api.proxy import router as proxy_router
from gateshield.api.system import router as system_router
from gateshield.core.config import Settings, get_settings
from gateshield.core.exceptions import register_exception_handlers
from gateshield.core.logging import configure_logging
from gateshield.middleware.request_id import RequestIDMiddleware
from gateshield.middleware.security_headers import SecurityHeadersMiddleware
from gateshield.services.auth import ApiKeyService
from gateshield.services.rate_limit_store import RateLimitPolicyStore
from gateshield.services.rate_limiter import RateLimitRule
from gateshield.services.redis_client import create_redis_client


def create_app(
    settings: Settings | None = None,
    http_client: httpx.AsyncClient | None = None,
    redis_client: Redis | None = None,
) -> FastAPI:
    """Build and configure the GateShield FastAPI application."""
    active_settings = settings or get_settings()
    configure_logging(active_settings.log_level)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        owns_http = http_client is None
        owns_redis = redis_client is None

        client = http_client or httpx.AsyncClient(
            timeout=httpx.Timeout(active_settings.upstream_timeout_seconds),
            limits=httpx.Limits(
                max_connections=active_settings.proxy_max_connections,
                max_keepalive_connections=active_settings.proxy_max_keepalive_connections,
            ),
        )
        r_client = redis_client or create_redis_client(active_settings.redis_url)

        application.state.http_client = client
        application.state.redis_client = r_client
        try:
            yield
        finally:
            if owns_http:
                await client.aclose()
            if owns_redis:
                await r_client.aclose()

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
    if redis_client is not None:
        application.state.redis_client = redis_client

    default_rule = RateLimitRule(
        max_requests=active_settings.rate_limit_default_requests,
        window_seconds=active_settings.rate_limit_default_window_seconds,
    )
    route_rules = {
        route: RateLimitRule(
            max_requests=cfg["max_requests"],
            window_seconds=cfg["window_seconds"],
        )
        for route, cfg in active_settings.rate_limit_routes.items()
    }
    application.state.rate_limit_store = RateLimitPolicyStore(
        default_rule=default_rule,
        route_rules=route_rules,
        config_path=active_settings.rate_limit_config_path,
    )

    application.state.auth_service = ApiKeyService(
        hash_secret=active_settings.api_key_hash_secret,
    )

    if active_settings.security_headers_enabled:
        application.add_middleware(SecurityHeadersMiddleware)
    application.add_middleware(RequestIDMiddleware)
    register_exception_handlers(application)
    application.include_router(system_router)
    application.include_router(admin_router)
    application.include_router(proxy_router)

    return application


app = create_app()
