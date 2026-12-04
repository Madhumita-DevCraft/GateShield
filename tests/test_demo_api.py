"""Tests for strictly guarded DEMO_MODE endpoints (/demo/*)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import fakeredis.aioredis
import httpx
import pytest

from gateshield.core.config import Settings
from gateshield.db.models import Base, RequestAuditLog
from gateshield.main import create_app
from gateshield.mock_upstream import mock_app


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.anyio
async def test_demo_routes_disabled_by_default(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'demo_off.db').as_posix()}"
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    settings = Settings(app_env="test", database_url=db_url)
    assert settings.demo_mode is False
    app = create_app(settings=settings, redis_client=redis_client)

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as client:
            assert (await client.get("/demo/status")).status_code == 404
            assert (await client.post("/demo/session")).status_code == 404
            assert (await client.post("/demo/ai/train")).status_code == 404
    finally:
        await redis_client.aclose()
        await app.state.db_engine.dispose()


@pytest.mark.anyio
async def test_demo_session_status_and_rate_limits(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'demo_on.db').as_posix()}"
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mock_app),
        base_url="http://upstream.local",
    ) as upstream:
        settings = Settings(
            app_env="test",
            demo_mode=True,
            database_url=db_url,
            upstream_base_url="http://upstream.local",
            admin_api_key="super-secret-admin-key",
            api_key_hash_secret="demo-hmac-secret",
        )
        app = create_app(settings=settings, http_client=upstream, redis_client=redis_client)
        async with app.state.db_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                base_url="http://gateway.local",
            ) as client:
                status_resp = await client.get("/demo/status")
                assert status_resp.status_code == 200
                status_data = status_resp.json()
                assert status_data["gateway_status"] == "ready"
                assert "super-secret-admin-key" not in status_resp.text

                # Key creation works and returns a valid working API key
                sess_resp = await client.post("/demo/session")
                assert sess_resp.status_code == 201
                api_key = sess_resp.json()["api_key"]
                assert "super-secret-admin-key" not in sess_resp.text

                proxy_resp = await client.get("/proxy/echo", headers={"X-API-Key": api_key})
                assert proxy_resp.status_code == 200

                # Key creation is rate-limited at 10 per 60s
                for _ in range(9):
                    assert (await client.post("/demo/session")).status_code == 201
                limited = await client.post("/demo/session")
                assert limited.status_code == 429

                # Activity endpoint returns real recent requests
                act_resp = await client.get("/demo/activity")
                assert act_resp.status_code == 200
                assert act_resp.json()["summary"]["total_requests"] == 1

                # No approve endpoint exists in /demo
                no_approve = await client.post("/demo/ai/recommendations/1/approve")
                assert no_approve.status_code == 404
        finally:
            await redis_client.aclose()
            await app.state.db_engine.dispose()


@pytest.mark.anyio
async def test_demo_ai_train_detect_and_rate_limits(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'demo_ai.db').as_posix()}"
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    settings = Settings(
        app_env="test",
        demo_mode=True,
        database_url=db_url,
        ai_enabled=True,
    )
    app = create_app(settings=settings, redis_client=redis_client)
    async with app.state.db_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as client:
            # Insufficient data returns 400
            too_few = await client.post("/demo/ai/train")
            assert too_few.status_code == 400

            # Seed 6 windows
            base = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)
            async with app.state.db_session_factory() as session:
                for m in range(6):
                    session.add(
                        RequestAuditLog(
                            request_id=f"demo-ai-{m}",
                            client_id="demo-c1",
                            method="GET",
                            path="/proxy/echo",
                            upstream_service="http://u1.local",
                            status_code=200,
                            latency_ms=10.0 + m,
                            rate_limit_decision="allowed",
                            circuit_breaker_state="CLOSED",
                            created_at=base + timedelta(minutes=m),
                        )
                    )
                await session.commit()

            assert (await client.post("/demo/ai/train")).status_code == 200
            assert (await client.post("/demo/ai/train")).status_code == 200
            # 4th train within 60s hits 429 rate limit
            assert (await client.post("/demo/ai/train")).status_code == 429

            detect_resp = await client.post("/demo/ai/detect")
            assert detect_resp.status_code == 200
            overview = await client.get("/demo/ai/overview")
            assert overview.status_code == 200
            assert overview.json()["is_trained"] is True
    finally:
        await redis_client.aclose()
        await app.state.db_engine.dispose()
