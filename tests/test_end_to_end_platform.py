"""End-to-end platform integration test covering all GateShield subsystems."""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

import fakeredis.aioredis
import httpx
import pytest
from alembic import command
from alembic.config import Config

from gateshield.core.config import Settings
from gateshield.db.models import RequestAuditLog
from gateshield.main import create_app


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.anyio
async def test_full_gateshield_lifecycle_end_to_end(tmp_path: Path) -> None:
    db_file = tmp_path / "e2e.db"
    db_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", db_url)
    await asyncio.to_thread(command.upgrade, cfg, "head")

    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    seen_upstreams: list[str] = []

    def upstream_handler(request: httpx.Request) -> httpx.Response:
        seen_upstreams.append(f"{request.url.scheme}://{request.url.host}")
        return httpx.Response(200, json={"service": "upstream", "path": request.url.path})

    upstream_client = httpx.AsyncClient(transport=httpx.MockTransport(upstream_handler))
    settings = Settings(
        app_env="test",
        auth_required=True,
        api_key_hash_secret="e2e-hmac-secret",
        admin_api_key="e2e-admin-key",
        database_url=db_url,
        upstream_urls=["http://u1.local", "http://u2.local"],
        rate_limit_enabled=True,
        rate_limit_default_requests=2,
        rate_limit_default_window_seconds=60,
        circuit_breaker_enabled=True,
        ai_enabled=True,
        ai_model_path=str(tmp_path / "models" / "e2e.joblib"),
    )
    app = create_app(settings=settings, http_client=upstream_client, redis_client=redis_client)
    admin_headers = {"X-Admin-Key": "e2e-admin-key"}

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as client:
            # 1. Health & Readiness
            assert (await client.get("/health")).status_code == 200
            ready = await client.get("/health/ready")
            assert ready.status_code == 200
            assert ready.json()["redis"] == "connected"
            assert ready.json()["database"] == "connected"

            # 2. Register API client
            client_resp = await client.post(
                "/admin/clients",
                headers=admin_headers,
                json={"name": "e2e-consumer"},
            )
            assert client_resp.status_code == 201
            created_client = client_resp.json()
            api_key = created_client["api_key"]
            client_id = created_client["client_id"]

            # 3. Authenticated reverse proxy across load-balanced upstreams + rate limit
            r1 = await client.get(
                "/proxy/orders",
                headers={"X-API-Key": api_key, "X-Request-ID": "e2e-req-1"},
            )
            r2 = await client.get(
                "/proxy/orders",
                headers={"X-API-Key": api_key, "X-Request-ID": "e2e-req-2"},
            )
            r3 = await client.get(
                "/proxy/orders",
                headers={"X-API-Key": api_key, "X-Request-ID": "e2e-req-3"},
            )
            assert r1.status_code == 200
            assert r2.status_code == 200
            assert r3.status_code == 429
            assert set(seen_upstreams) == {"http://u1.local", "http://u2.local"}
            assert r1.headers["X-Request-ID"] == "e2e-req-1"
            assert "X-Content-Type-Options" in r1.headers

            # 4. Audit logs & analytics & Prometheus metrics
            logs_resp = await client.get(
                f"/admin/audit-logs?client_id={client_id}",
                headers=admin_headers,
            )
            assert logs_resp.status_code == 200
            assert len(logs_resp.json()) == 3

            summary_resp = await client.get("/admin/analytics/summary", headers=admin_headers)
            assert summary_resp.status_code == 200
            assert summary_resp.json()["total_requests"] == 3
            assert summary_resp.json()["rate_limited_requests"] == 1

            metrics_resp = await client.get("/metrics")
            assert metrics_resp.status_code == 200
            assert "gateshield_requests_total" in metrics_resp.text

            # 5. Seed baseline windows + burst anomaly -> Train -> Detect -> Recommend -> Approve
            base = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)
            async with app.state.db_session_factory() as session:
                for m in range(10):
                    for j in range(3):
                        session.add(
                            RequestAuditLog(
                                request_id=f"e2e-base-{m}-{j}",
                                client_id="steady-client",
                                method="GET",
                                path="/proxy/orders",
                                upstream_service="http://u1.local",
                                status_code=200,
                                latency_ms=11.0,
                                rate_limit_decision="allowed",
                                circuit_breaker_state="CLOSED",
                                created_at=base + timedelta(minutes=m, seconds=j * 5),
                            )
                        )
                for b in range(40):
                    session.add(
                        RequestAuditLog(
                            request_id=f"e2e-burst-{b}",
                            client_id="burst-client",
                            method="GET",
                            path="/proxy/orders",
                            upstream_service="http://u1.local",
                            status_code=429,
                            latency_ms=300.0,
                            rate_limit_decision="denied",
                            circuit_breaker_state="CLOSED",
                            created_at=base + timedelta(minutes=15, seconds=b),
                        )
                    )
                await session.commit()

            assert (await client.post("/admin/ai/train", headers=admin_headers)).status_code == 200
            detect = await client.post("/admin/ai/detect", headers=admin_headers)
            assert detect.status_code == 200
            assert detect.json()["anomalies_detected"] >= 1

            gen = await client.post("/admin/ai/recommendations/generate", headers=admin_headers)
            assert gen.status_code == 200
            pending_recs = gen.json()
            assert len(pending_recs) >= 1
            rec_id = pending_recs[0]["id"]

            approve = await client.post(
                f"/admin/ai/recommendations/{rec_id}/approve",
                headers=admin_headers,
                json={"reviewed_by": "release-qa"},
            )
            assert approve.status_code == 200
            assert approve.json()["status"] == "approved"

            # 6. Read-only monitoring assistant
            assist = await client.post(
                "/admin/ai/assistant/query",
                headers=admin_headers,
                json={"question": "Summarize anomalies and gateway health"},
            )
            assert assist.status_code == 200
            assert assist.json()["read_only"] is True

            # 7. Revoke API client -> key immediately rejected
            revoke = await client.post(
                f"/admin/clients/{client_id}/revoke",
                headers=admin_headers,
            )
            assert revoke.status_code == 200
            assert revoke.json()["is_active"] is False

            rejected = await client.get("/proxy/orders", headers={"X-API-Key": api_key})
            assert rejected.status_code == 401
    finally:
        await upstream_client.aclose()
        await redis_client.aclose()
        await app.state.db_engine.dispose()
