"""Tests for Day 16 read-only AI monitoring assistant."""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import fakeredis.aioredis
import httpx
import pytest
from alembic import command
from alembic.config import Config

from gateshield.core.config import Settings
from gateshield.db.models import AnomalyEvent, PolicyRecommendation, RequestAuditLog
from gateshield.main import create_app


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _alembic_config(db_url: str) -> Config:
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


async def _prepare_db(tmp_path: Path, name: str = "assistant.db") -> str:
    db_file = tmp_path / name
    db_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    await asyncio.to_thread(command.upgrade, _alembic_config(db_url), "head")
    return db_url


@pytest.mark.anyio
async def test_monitoring_assistant_grounded_local_and_read_only(tmp_path: Path) -> None:
    db_url = await _prepare_db(tmp_path)
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    settings = Settings(
        app_env="test",
        auth_required=False,
        database_url=db_url,
        upstream_urls=["http://u1.local", "http://u2.local"],
        admin_api_key="admin-assist-secret",
        ai_enabled=True,
    )
    app = create_app(settings=settings, redis_client=redis_client)
    admin_headers = {"X-Admin-Key": "admin-assist-secret"}

    try:
        async with app.state.db_session_factory() as session:
            now = datetime(2026, 12, 5, 16, 0, tzinfo=UTC)
            session.add_all(
                [
                    RequestAuditLog(
                        request_id="ast-1",
                        client_id="cli-spike",
                        method="GET",
                        path="/proxy/orders",
                        upstream_service="http://u1.local",
                        status_code=200,
                        latency_ms=18.5,
                        rate_limit_decision="allowed",
                        circuit_breaker_state="CLOSED",
                        created_at=now,
                    ),
                    RequestAuditLog(
                        request_id="ast-2",
                        client_id="cli-spike",
                        method="GET",
                        path="/proxy/orders",
                        upstream_service="http://u1.local",
                        status_code=429,
                        latency_ms=4.0,
                        rate_limit_decision="denied",
                        circuit_breaker_state="CLOSED",
                        created_at=now,
                    ),
                    AnomalyEvent(
                        window_start=now,
                        client_id="cli-spike",
                        anomaly_score=-0.31,
                        request_count=120,
                        error_rate=0.5,
                        rate_limited_ratio=0.5,
                        avg_latency_ms=11.25,
                        p95_latency_ms=18.5,
                        unique_paths=1,
                        reasons_json=json.dumps(["elevated_request_count"]),
                    ),
                    PolicyRecommendation(
                        client_id="cli-spike",
                        route_pattern="/proxy/orders",
                        current_max_requests=60,
                        recommended_max_requests=30,
                        window_seconds=60,
                        rationale="Spike detected.",
                        status="pending",
                    ),
                ]
            )
            await session.commit()

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as client:
            assert (
                await client.post(
                    "/admin/ai/assistant/query",
                    json={"question": "Any anomalies?"},
                )
            ).status_code == 401

            resp = await client.post(
                "/admin/ai/assistant/query",
                headers=admin_headers,
                json={"question": "What traffic anomalies and errors occurred?"},
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["mode"] == "grounded_local"
            assert data["read_only"] is True
            assert "cli-spike" in data["answer"]
            assert data["evidence"]["pending_recommendations"] == 1
            assert data["evidence"]["analytics"]["total_requests"] == 2

            health_resp = await client.post(
                "/admin/ai/assistant/query",
                headers=admin_headers,
                json={"question": "How is upstream and circuit breaker health?"},
            )
            assert health_resp.status_code == 200
            assert "2/2" in health_resp.json()["answer"]

        # Read-only guarantee: policy store was never modified
        assert "/proxy/orders" not in app.state.rate_limit_store.get_route_rules()
    finally:
        await redis_client.aclose()
        await app.state.db_engine.dispose()


@pytest.mark.anyio
async def test_monitoring_assistant_llm_and_fallback(tmp_path: Path) -> None:
    db_url = await _prepare_db(tmp_path, "assistant_llm.db")
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    should_fail = False

    def llm_handler(request: httpx.Request) -> httpx.Response:
        if should_fail:
            return httpx.Response(502, json={"error": "llm unavailable"})
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "LLM summary: 0 anomalies detected."}}]},
        )

    llm_client = httpx.AsyncClient(transport=httpx.MockTransport(llm_handler))
    settings = Settings(
        app_env="test",
        auth_required=False,
        database_url=db_url,
        admin_api_key="admin-assist-secret",
        ai_enabled=True,
        ai_assistant_llm_url="https://llm.local/v1/chat/completions",
        ai_assistant_llm_api_key="test-llm-key",
    )
    app = create_app(settings=settings, http_client=llm_client, redis_client=redis_client)
    admin_headers = {"X-Admin-Key": "admin-assist-secret"}

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as client:
            r1 = await client.post(
                "/admin/ai/assistant/query",
                headers=admin_headers,
                json={"question": "Give me a gateway overview"},
            )
            assert r1.status_code == 200
            assert r1.json()["mode"] == "llm_assisted"
            assert r1.json()["read_only"] is True
            assert "LLM summary" in r1.json()["answer"]

            should_fail = True
            r2 = await client.post(
                "/admin/ai/assistant/query",
                headers=admin_headers,
                json={"question": "Give me a gateway overview"},
            )
            assert r2.status_code == 200
            assert r2.json()["mode"] == "grounded_local"
    finally:
        await llm_client.aclose()
        await redis_client.aclose()
        await app.state.db_engine.dispose()
