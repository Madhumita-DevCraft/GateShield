"""Tests for Day 10 asynchronous audit logging and traffic analytics."""

import asyncio
import json
from pathlib import Path

import fakeredis.aioredis
import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from gateshield.core.config import Settings
from gateshield.db.models import RequestAuditLog
from gateshield.main import create_app


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _alembic_config(db_url: str) -> Config:
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


async def _prepare_db(tmp_path: Path, name: str = "audit.db") -> str:
    db_file = tmp_path / name
    db_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    await asyncio.to_thread(command.upgrade, _alembic_config(db_url), "head")
    return db_url


@pytest.mark.anyio
async def test_audit_log_persists_request_id_and_upstream_metadata(tmp_path: Path) -> None:
    db_url = await _prepare_db(tmp_path)
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)

    def upstream_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": True, "path": request.url.path})

    upstream_client = httpx.AsyncClient(transport=httpx.MockTransport(upstream_handler))
    settings = Settings(
        app_env="test",
        auth_required=False,
        database_url=db_url,
        upstream_base_url="http://upstream-a.local",
        rate_limit_enabled=True,
        rate_limit_default_requests=10,
        rate_limit_default_window_seconds=60,
        admin_api_key="admin-secret",
    )
    app = create_app(settings=settings, http_client=upstream_client, redis_client=redis_client)

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as client:
            resp = await client.get(
                "/proxy/orders",
                headers={
                    "X-Request-ID": "req-audit-101",
                    "X-Client-ID": "cli-alpha",
                    "Authorization": "Bearer super-secret-token",
                    "Cookie": "session=secret-cookie",
                },
            )
        assert resp.status_code == 200
        assert resp.headers["X-Request-ID"] == "req-audit-101"

        async with app.state.db_session_factory() as session:
            logs = (await session.scalars(select(RequestAuditLog))).all()

        assert len(logs) == 1
        entry = logs[0]
        assert entry.request_id == "req-audit-101"
        assert entry.client_id == "cli-alpha"
        assert entry.method == "GET"
        assert entry.path == "/proxy/orders"
        assert entry.upstream_service == "http://upstream-a.local"
        assert entry.status_code == 200
        assert entry.latency_ms >= 0.0
        assert entry.rate_limit_decision == "allowed"
        assert entry.circuit_breaker_state == "CLOSED"

        # Ensure sensitive credentials never appear anywhere in persisted audit columns
        serialized = json.dumps(
            {
                "request_id": entry.request_id,
                "client_id": entry.client_id,
                "method": entry.method,
                "path": entry.path,
                "upstream_service": entry.upstream_service,
            }
        )
        assert "super-secret-token" not in serialized
        assert "secret-cookie" not in serialized
    finally:
        await upstream_client.aclose()
        await redis_client.aclose()
        await app.state.db_engine.dispose()


@pytest.mark.anyio
async def test_audit_log_records_rate_limit_and_circuit_breaker_events(tmp_path: Path) -> None:
    db_url = await _prepare_db(tmp_path, "resilience.db")
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)

    def failing_upstream(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "upstream down"})

    upstream_client = httpx.AsyncClient(transport=httpx.MockTransport(failing_upstream))
    settings = Settings(
        app_env="test",
        auth_required=False,
        database_url=db_url,
        upstream_base_url="http://upstream-b.local",
        rate_limit_enabled=True,
        rate_limit_default_requests=3,
        rate_limit_default_window_seconds=60,
        circuit_breaker_enabled=True,
        circuit_breaker_failure_threshold=2,
        circuit_breaker_recovery_timeout_seconds=60.0,
    )
    app = create_app(settings=settings, http_client=upstream_client, redis_client=redis_client)

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as client:
            r1 = await client.get("/proxy/items", headers={"X-Client-ID": "cli-1"})
            r2 = await client.get("/proxy/items", headers={"X-Client-ID": "cli-1"})
            r3 = await client.get("/proxy/items", headers={"X-Client-ID": "cli-1"})
            r4 = await client.get("/proxy/items", headers={"X-Client-ID": "cli-1"})

        assert r1.status_code == 503
        assert r2.status_code == 503
        assert r3.status_code == 503  # circuit breaker OPEN
        assert r4.status_code == 429  # rate limit exceeded (limit=3)

        async with app.state.db_session_factory() as session:
            logs = (
                await session.scalars(
                    select(RequestAuditLog).order_by(RequestAuditLog.id.asc())
                )
            ).all()

        assert len(logs) == 4
        assert logs[1].circuit_breaker_state == "OPEN"
        assert logs[2].circuit_breaker_state == "OPEN"
        assert logs[2].upstream_service is None
        assert logs[3].status_code == 429
        assert logs[3].rate_limit_decision == "denied"
    finally:
        await upstream_client.aclose()
        await redis_client.aclose()
        await app.state.db_engine.dispose()


@pytest.mark.anyio
async def test_audit_db_failure_logged_visibly_without_crashing_proxy(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    db_url = await _prepare_db(tmp_path, "broken.db")
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)

    def upstream_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "healthy"})

    upstream_client = httpx.AsyncClient(transport=httpx.MockTransport(upstream_handler))
    settings = Settings(
        app_env="test",
        auth_required=False,
        database_url=db_url,
        upstream_base_url="http://upstream-c.local",
    )
    app = create_app(settings=settings, http_client=upstream_client, redis_client=redis_client)

    class BrokenSessionContext:
        async def __aenter__(self) -> None:
            raise OperationalError("INSERT", {}, Exception("disk I/O error"))

        async def __aexit__(self, exc_type: object, exc: object, tb: object) -> None:
            return None

    app.state.audit_service._session_factory = lambda: BrokenSessionContext()

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as client:
            resp = await client.get("/proxy/ping", headers={"X-Request-ID": "req-fail-db"})

        assert resp.status_code == 200
        assert resp.json() == {"status": "healthy"}

        captured = capsys.readouterr()
        assert "audit.db_write_failed" in captured.err
        assert "req-fail-db" in captured.err
    finally:
        await upstream_client.aclose()
        await redis_client.aclose()
        await app.state.db_engine.dispose()


@pytest.mark.anyio
async def test_admin_audit_logs_and_analytics_summary(tmp_path: Path) -> None:
    db_url = await _prepare_db(tmp_path, "analytics.db")
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)

    def upstream_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/fail":
            return httpx.Response(500, json={"error": "boom"})
        return httpx.Response(200, json={"ok": True})

    upstream_client = httpx.AsyncClient(transport=httpx.MockTransport(upstream_handler))
    settings = Settings(
        app_env="test",
        auth_required=False,
        database_url=db_url,
        upstream_base_url="http://upstream-d.local",
        rate_limit_enabled=True,
        rate_limit_default_requests=2,
        rate_limit_default_window_seconds=60,
        circuit_breaker_enabled=False,
        admin_api_key="top-secret-admin",
    )
    app = create_app(settings=settings, http_client=upstream_client, redis_client=redis_client)

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as client:
            # Unauthorized admin calls rejected
            unauth_logs = await client.get("/admin/audit-logs")
            unauth_stats = await client.get("/admin/analytics/summary")
            assert unauth_logs.status_code == 401
            assert unauth_stats.status_code == 401

            await client.get("/proxy/ok", headers={"X-Client-ID": "c1"})
            await client.get("/proxy/fail", headers={"X-Client-ID": "c1"})
            await client.get("/proxy/ok", headers={"X-Client-ID": "c1"})  # 429 rate limited
            await client.get("/proxy/ok", headers={"X-Client-ID": "c2"})

            admin_headers = {"X-Admin-Key": "top-secret-admin"}
            logs_resp = await client.get("/admin/audit-logs?client_id=c1", headers=admin_headers)
            assert logs_resp.status_code == 200
            c1_logs = logs_resp.json()
            assert len(c1_logs) == 3
            assert all(item["client_id"] == "c1" for item in c1_logs)

            filtered_429 = await client.get(
                "/admin/audit-logs?status_code=429",
                headers=admin_headers,
            )
            assert filtered_429.status_code == 200
            assert len(filtered_429.json()) == 1

            summary_resp = await client.get("/admin/analytics/summary", headers=admin_headers)
            assert summary_resp.status_code == 200
            summary = summary_resp.json()
            assert summary["total_requests"] == 4
            assert summary["error_requests"] == 2  # 500 and 429
            assert summary["error_rate"] == 0.5
            assert summary["rate_limited_requests"] == 1
            assert summary["status_breakdown"] == {"200": 2, "429": 1, "500": 1}
            assert summary["top_paths"][0]["path"] == "/proxy/ok"
            assert summary["top_paths"][0]["count"] == 3
    finally:
        await upstream_client.aclose()
        await redis_client.aclose()
        await app.state.db_engine.dispose()
