"""Tests for Day 15 human-in-the-loop rate-limit policy recommendations."""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import fakeredis.aioredis
import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select

from gateshield.core.config import Settings
from gateshield.db.models import AnomalyEvent, GatewayConfig, RequestAuditLog
from gateshield.db.session import create_async_engine_and_session
from gateshield.main import create_app


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _alembic_config(db_url: str) -> Config:
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


async def _prepare_db(tmp_path: Path, name: str = "recs.db") -> str:
    db_file = tmp_path / name
    db_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    await asyncio.to_thread(command.upgrade, _alembic_config(db_url), "head")
    return db_url


@pytest.mark.anyio
async def test_alembic_creates_policy_recommendations_table(tmp_path: Path) -> None:
    db_url = await _prepare_db(tmp_path, "schema_rec.db")
    engine, _ = create_async_engine_and_session(db_url)
    try:
        async with engine.connect() as conn:
            tables = await conn.run_sync(lambda sc: inspect(sc).get_table_names())
        assert "policy_recommendations" in tables
    finally:
        await engine.dispose()


@pytest.mark.anyio
async def test_recommendation_generate_approve_and_reject_workflow(tmp_path: Path) -> None:
    db_url = await _prepare_db(tmp_path)
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)

    def upstream_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": True})

    upstream_client = httpx.AsyncClient(transport=httpx.MockTransport(upstream_handler))
    settings = Settings(
        app_env="test",
        auth_required=False,
        database_url=db_url,
        upstream_base_url="http://upstream-rec.local",
        rate_limit_enabled=True,
        rate_limit_default_requests=20,
        rate_limit_default_window_seconds=60,
        admin_api_key="admin-rec-secret",
        ai_enabled=True,
    )
    app = create_app(settings=settings, http_client=upstream_client, redis_client=redis_client)
    admin_headers = {"X-Admin-Key": "admin-rec-secret"}

    try:
        async with app.state.db_session_factory() as session:
            now = datetime(2026, 12, 5, 14, 0, tzinfo=UTC)
            session.add_all(
                [
                    RequestAuditLog(
                        request_id="rec-log-1",
                        client_id="cli-burst",
                        method="GET",
                        path="/proxy/hot",
                        upstream_service="http://upstream-rec.local",
                        status_code=200,
                        latency_ms=10.0,
                        rate_limit_decision="allowed",
                        circuit_breaker_state="CLOSED",
                        created_at=now,
                    ),
                    AnomalyEvent(
                        window_start=now,
                        client_id="cli-burst",
                        anomaly_score=-0.25,
                        request_count=200,
                        error_rate=0.5,
                        rate_limited_ratio=0.4,
                        avg_latency_ms=120.0,
                        p95_latency_ms=300.0,
                        unique_paths=1,
                        reasons_json=json.dumps(["elevated_request_count", "high_error_rate"]),
                    ),
                    AnomalyEvent(
                        window_start=now,
                        client_id="cli-other",
                        anomaly_score=-0.12,
                        request_count=40,
                        error_rate=0.1,
                        rate_limited_ratio=0.0,
                        avg_latency_ms=200.0,
                        p95_latency_ms=400.0,
                        unique_paths=1,
                        reasons_json=json.dumps(["latency_spike"]),
                    ),
                ]
            )
            await session.commit()

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as client:
            # Unauthorized rejected
            assert (await client.get("/admin/ai/recommendations")).status_code == 401

            gen_resp = await client.post(
                "/admin/ai/recommendations/generate",
                headers=admin_headers,
            )
            assert gen_resp.status_code == 200
            recs = gen_resp.json()
            assert len(recs) == 2
            assert all(r["status"] == "pending" for r in recs)

            # Policy store must NOT be modified while recommendations are pending
            assert "/proxy/hot" not in app.state.rate_limit_store.get_route_rules()

            hot_rec = next(r for r in recs if r["client_id"] == "cli-burst")
            other_rec = next(r for r in recs if r["client_id"] == "cli-other")
            assert hot_rec["route_pattern"] == "/proxy/hot"
            assert hot_rec["current_max_requests"] == 20
            assert hot_rec["recommended_max_requests"] == 10

            # Approve cli-burst recommendation -> applies rule & persists GatewayConfig
            approve_resp = await client.post(
                f"/admin/ai/recommendations/{hot_rec['id']}/approve",
                headers=admin_headers,
                json={"reviewed_by": "sre-lead"},
            )
            assert approve_resp.status_code == 200
            approved = approve_resp.json()
            assert approved["status"] == "approved"
            assert approved["reviewed_by"] == "sre-lead"

            active_rules = app.state.rate_limit_store.get_route_rules()
            assert active_rules["/proxy/hot"].max_requests == 10

            # Duplicate approval -> 409 Conflict
            dup_resp = await client.post(
                f"/admin/ai/recommendations/{hot_rec['id']}/approve",
                headers=admin_headers,
            )
            assert dup_resp.status_code == 409

            # Reject cli-other recommendation -> leaves /proxy/* untouched
            reject_resp = await client.post(
                f"/admin/ai/recommendations/{other_rec['id']}/reject",
                headers=admin_headers,
                json={"reviewed_by": "sre-lead"},
            )
            assert reject_resp.status_code == 200
            assert reject_resp.json()["status"] == "rejected"
            assert "/proxy/*" not in app.state.rate_limit_store.get_route_rules()

            # Verify GatewayConfig persisted in DB
            async with app.state.db_session_factory() as session:
                cfg = await session.scalar(
                    select(GatewayConfig).where(GatewayConfig.route_pattern == "/proxy/hot")
                )
            assert cfg is not None
            assert cfg.max_requests == 10
    finally:
        await upstream_client.aclose()
        await redis_client.aclose()
        await app.state.db_engine.dispose()
