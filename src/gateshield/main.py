"""FastAPI application factory for GateShield."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

import httpx
from fastapi import FastAPI
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine

from gateshield.api.admin import router as admin_router
from gateshield.api.demo import router as demo_router
from gateshield.api.proxy import router as proxy_router
from gateshield.api.system import router as system_router
from gateshield.core.config import Settings, get_settings
from gateshield.core.exceptions import register_exception_handlers
from gateshield.core.logging import configure_logging
from gateshield.db.session import create_async_engine_and_session
from gateshield.middleware.request_id import RequestIDMiddleware
from gateshield.middleware.security_headers import SecurityHeadersMiddleware
from gateshield.ml.assistant import MonitoringAssistantService
from gateshield.ml.recommendations import RecommendationService
from gateshield.ml.service import IntelligenceService
from gateshield.services.audit import AuditService
from gateshield.services.auth import ApiKeyService
from gateshield.services.circuit_breaker import CircuitBreaker
from gateshield.services.load_balancer import RoundRobinLoadBalancer
from gateshield.services.metrics import GatewayMetrics
from gateshield.services.rate_limit_store import RateLimitPolicyStore
from gateshield.services.rate_limiter import RateLimitRule
from gateshield.services.redis_client import create_redis_client


async def _health_check_loop(
    load_balancer: RoundRobinLoadBalancer,
    http_client: httpx.AsyncClient,
    interval_seconds: float,
) -> None:
    """Periodically probe upstream instances in the background."""
    while True:
        await load_balancer.check_all(http_client)
        await asyncio.sleep(interval_seconds)


def create_app(
    settings: Settings | None = None,
    http_client: httpx.AsyncClient | None = None,
    redis_client: Redis | None = None,
    db_engine: AsyncEngine | None = None,
) -> FastAPI:
    """Build and configure the GateShield FastAPI application."""
    active_settings = settings or get_settings()
    configure_logging(active_settings.log_level)

    load_balancer = RoundRobinLoadBalancer(
        urls=active_settings.resolved_upstream_urls,
        health_check_path=active_settings.health_check_path,
        health_check_timeout_seconds=active_settings.health_check_timeout_seconds,
    )

    owns_db = db_engine is None
    if db_engine is None:
        engine, session_factory = create_async_engine_and_session(
            active_settings.database_url,
            echo=active_settings.database_echo,
        )
    else:
        from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

        engine = db_engine
        session_factory = async_sessionmaker(
            bind=engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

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
        application.state.db_engine = engine
        application.state.db_session_factory = session_factory

        health_task: asyncio.Task[None] | None = None
        if active_settings.health_check_enabled and active_settings.app_env != "test":
            health_task = asyncio.create_task(
                _health_check_loop(
                    load_balancer,
                    client,
                    active_settings.health_check_interval_seconds,
                )
            )
        try:
            yield
        finally:
            if health_task is not None:
                health_task.cancel()
                with suppress(asyncio.CancelledError):
                    await health_task
            if owns_http:
                await client.aclose()
            if owns_redis:
                await r_client.aclose()
            if owns_db:
                await engine.dispose()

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

    application.state.db_engine = engine
    application.state.db_session_factory = session_factory
    application.state.audit_service = AuditService(session_factory)
    application.state.intelligence_service = (
        IntelligenceService(
            session_factory,
            window_seconds=active_settings.ai_window_seconds,
            contamination=active_settings.ai_contamination,
            model_path=active_settings.ai_model_path,
        )
        if active_settings.ai_enabled
        else None
    )
    application.state.recommendation_service = (
        RecommendationService(
            session_factory,
            policy_store=application.state.rate_limit_store,
        )
        if active_settings.ai_enabled
        else None
    )
    application.state.metrics = GatewayMetrics()
    application.state.load_balancer = load_balancer
    application.state.circuit_breaker = (
        CircuitBreaker(
            failure_threshold=active_settings.circuit_breaker_failure_threshold,
            recovery_timeout_seconds=active_settings.circuit_breaker_recovery_timeout_seconds,
        )
        if active_settings.circuit_breaker_enabled
        else None
    )
    application.state.assistant_service = (
        MonitoringAssistantService(
            session_factory=session_factory,
            audit_service=application.state.audit_service,
            load_balancer=load_balancer,
            circuit_breaker=application.state.circuit_breaker,
            llm_url=active_settings.ai_assistant_llm_url,
            llm_api_key=active_settings.ai_assistant_llm_api_key,
            llm_model=active_settings.ai_assistant_llm_model,
            http_client=http_client,
        )
        if active_settings.ai_enabled
        else None
    )
    application.state.auth_service = ApiKeyService(
        hash_secret=active_settings.api_key_hash_secret,
        session_factory=session_factory,
    )

    if active_settings.security_headers_enabled:
        application.add_middleware(SecurityHeadersMiddleware)
    application.add_middleware(RequestIDMiddleware)
    register_exception_handlers(application)
    application.include_router(system_router)
    application.include_router(admin_router)
    if active_settings.demo_mode:
        application.include_router(demo_router)
    application.include_router(proxy_router)

    return application


app = create_app()
