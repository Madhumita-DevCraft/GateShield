"""Tests for Day 14 ML intelligence API endpoints, persistence, and AI isolation."""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

import fakeredis.aioredis
import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from gateshield.core.config import Settings
from gateshield.db.models import RequestAuditLog
from gateshield.db.session import create_async_engine_and_session
from gateshield.main import create_app


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _alembic_config(db_url: str) -> Config:
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


async def _prepare_db(tmp_path: Path, name: str = "ml_api.db") -> str:
    db_file = tmp_path / name
    db_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    await asyncio.to_thread(command.upgrade, _alembic_config(db_url), "head")
    return db_url


@pytest.mark.anyio
async def test_alembic_creates_anomaly_events_table(tmp_path: Path) -> None:
    db_url = await _prepare_db(tmp_path, "schema.db")
    engine, _ = create_async_engine_and_session(db_url)
    try:
        async with engine.connect() as conn:
            tables = await conn.run_sync(lambda sc: inspect(sc).get_table_names())
        assert "anomaly_events" in tables
    finally:
        await engine.dispose()


@pytest.mark.anyio
async def test_ai_train_detect_and_list_anomalies_flow(tmp_path: Path) -> None:
    db_url = await _prepare_db(tmp_path)
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    model_file = tmp_path / "models" / "detector.joblib"
    settings = Settings(
        app_env="test",
        auth_required=False,
        database_url=db_url,
        admin_api_key="admin-ai-secret",
        ai_enabled=True,
        ai_window_seconds=60,
        ai_contamination=0.05,
        ai_model_path=str(model_file),
    )
    app = create_app(settings=settings, redis_client=redis_client)
    admin_headers = {"X-Admin-Key": "admin-ai-secret"}

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as client:
            # Unauthorized rejected
            unauth = await client.post("/admin/ai/train")
            assert unauth.status_code == 401

            # Detect before train -> 409
            not_ready = await client.post("/admin/ai/detect", headers=admin_headers)
            assert not_ready.status_code == 409

            # Train with empty logs -> 400
            too_few = await client.post("/admin/ai/train", headers=admin_headers)
            assert too_few.status_code == 400

            # Seed 15 normal windows + 1 anomalous burst window in audit logs
            base = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)
            async with app.state.db_session_factory() as session:
                for minute in range(15):
                    for req_i in range(4):
                        session.add(
                            RequestAuditLog(
                                request_id=f"norm-{minute}-{req_i}",
                                client_id="cli-steady",
                                method="GET",
                                path="/proxy/orders",
                                upstream_service="http://upstream.local",
                                status_code=200,
                                latency_ms=12.0 + req_i,
                                rate_limit_decision="allowed",
                                circuit_breaker_state="CLOSED",
                                created_at=base + timedelta(minutes=minute, seconds=req_i * 5),
                            )
                        )
                # Anomalous burst window: 50 requests with 500s, 429s, and high latency
                for burst_i in range(50):
                    session.add(
                        RequestAuditLog(
                            request_id=f"burst-{burst_i}",
                            client_id="cli-attacker",
                            method="GET",
                            path=f"/proxy/scan/{burst_i}",
                            upstream_service="http://upstream.local",
                            status_code=429 if burst_i % 2 == 0 else 500,
                            latency_ms=450.0,
                            rate_limit_decision="denied" if burst_i % 2 == 0 else "allowed",
                            circuit_breaker_state="CLOSED",
                            created_at=base + timedelta(minutes=20, seconds=burst_i),
                        )
                    )
                await session.commit()

            train_resp = await client.post("/admin/ai/train", headers=admin_headers)
            assert train_resp.status_code == 200
            train_data = train_resp.json()
            assert train_data["sample_count"] == 16
            assert model_file.exists()

            detect_resp = await client.post("/admin/ai/detect", headers=admin_headers)
            assert detect_resp.status_code == 200
            detect_data = detect_resp.json()
            assert detect_data["windows_evaluated"] == 16
            assert detect_data["anomalies_detected"] >= 1
            attacker_hits = [
                a for a in detect_data["anomalies"] if a["client_id"] == "cli-attacker"
            ]
            assert len(attacker_hits) == 1
            assert "elevated_request_count" in attacker_hits[0]["reasons"]

            list_resp = await client.get(
                "/admin/ai/anomalies?client_id=cli-attacker",
                headers=admin_headers,
            )
            assert list_resp.status_code == 200
            listed = list_resp.json()
            assert len(listed) == 1
            assert listed[0]["client_id"] == "cli-attacker"
            assert "high_error_rate" in listed[0]["reasons"]
    finally:
        await redis_client.aclose()
        await app.state.db_engine.dispose()


@pytest.mark.anyio
async def test_proxy_continues_working_when_ai_layer_disabled(tmp_path: Path) -> None:
    db_url = await _prepare_db(tmp_path, "ai_off.db")
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)

    def upstream_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"gateway": "still-up"})

    upstream_client = httpx.AsyncClient(transport=httpx.MockTransport(upstream_handler))
    settings = Settings(
        app_env="test",
        auth_required=False,
        database_url=db_url,
        upstream_base_url="http://upstream.local",
        admin_api_key="admin-ai-secret",
        ai_enabled=False,
    )
    app = create_app(settings=settings, http_client=upstream_client, redis_client=redis_client)

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as client:
            proxy_resp = await client.get("/proxy/orders")
            ai_resp = await client.get(
                "/admin/ai/anomalies",
                headers={"X-Admin-Key": "admin-ai-secret"},
            )
        assert proxy_resp.status_code == 200
        assert proxy_resp.json() == {"gateway": "still-up"}
        assert ai_resp.status_code == 503
    finally:
        await upstream_client.aclose()
        await redis_client.aclose()
        await app.state.db_engine.dispose()
