"""Tests for Day 9 SQLAlchemy 2.0 models, async sessions, and Alembic migrations."""

import asyncio
from pathlib import Path

import fakeredis.aioredis
import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select

from gateshield.core.config import Settings
from gateshield.db.models import ApiClient, GatewayConfig, RequestAuditLog
from gateshield.db.session import check_database_health, create_async_engine_and_session
from gateshield.main import create_app


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _alembic_config(db_url: str) -> Config:
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


@pytest.mark.anyio
async def test_alembic_upgrade_and_downgrade(tmp_path: Path) -> None:
    db_file = tmp_path / "migrations.db"
    db_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    cfg = _alembic_config(db_url)

    await asyncio.to_thread(command.upgrade, cfg, "head")

    engine, _ = create_async_engine_and_session(db_url)
    try:
        async with engine.connect() as conn:
            tables_after_up = await conn.run_sync(lambda sc: inspect(sc).get_table_names())
        assert {"api_clients", "gateway_configs", "request_audit_logs"}.issubset(
            set(tables_after_up)
        )
    finally:
        await engine.dispose()

    await asyncio.to_thread(command.downgrade, cfg, "base")

    engine2, _ = create_async_engine_and_session(db_url)
    try:
        async with engine2.connect() as conn:
            tables_after_down = await conn.run_sync(lambda sc: inspect(sc).get_table_names())
        assert "api_clients" not in tables_after_down
        assert "gateway_configs" not in tables_after_down
        assert "request_audit_logs" not in tables_after_down
    finally:
        await engine2.dispose()


@pytest.mark.anyio
async def test_orm_persistence_across_engine_restart(tmp_path: Path) -> None:
    db_file = tmp_path / "persist.db"
    db_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    await asyncio.to_thread(command.upgrade, _alembic_config(db_url), "head")

    engine1, session_factory1 = create_async_engine_and_session(db_url)
    try:
        assert await check_database_health(engine1) == "connected"
        async with session_factory1() as session:
            client = ApiClient(
                client_id="cli_db_001",
                name="analytics-worker",
                key_prefix="gs_live_db001",
                key_hash="hash_abc123",
                is_active=True,
            )
            cfg = GatewayConfig(
                route_pattern="/proxy/orders",
                max_requests=100,
                window_seconds=60,
            )
            audit = RequestAuditLog(
                request_id="req-db-1",
                client_id="cli_db_001",
                method="GET",
                path="/proxy/orders",
                upstream_service="http://127.0.0.1:8001",
                status_code=200,
                latency_ms=12.5,
                rate_limit_decision="allowed",
                circuit_breaker_state="CLOSED",
            )
            session.add_all([client, cfg, audit])
            await session.commit()
    finally:
        await engine1.dispose()

    # Simulate restart with a brand-new engine & session factory
    engine2, session_factory2 = create_async_engine_and_session(db_url)
    try:
        async with session_factory2() as session:
            loaded_client = await session.scalar(
                select(ApiClient).where(ApiClient.client_id == "cli_db_001")
            )
            loaded_log = await session.scalar(
                select(RequestAuditLog).where(RequestAuditLog.request_id == "req-db-1")
            )
            assert loaded_client is not None
            assert loaded_client.name == "analytics-worker"
            assert loaded_log is not None
            assert loaded_log.client_id == "cli_db_001"
            assert loaded_log.status_code == 200
    finally:
        await engine2.dispose()


@pytest.mark.anyio
async def test_readiness_endpoint_includes_database_status(tmp_path: Path) -> None:
    db_file = tmp_path / "ready.db"
    db_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    app = create_app(
        settings=Settings(app_env="test", database_url=db_url),
        redis_client=redis_client,
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://gateway.local",
    ) as client:
        resp = await client.get("/health/ready")

    await app.state.db_engine.dispose()
    assert resp.status_code == 200
    assert resp.json()["database"] == "connected"
    assert resp.json()["redis"] == "connected"
