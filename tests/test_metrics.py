"""Tests for Day 11 Prometheus metrics instrumentation and /metrics endpoint."""

from pathlib import Path

import fakeredis.aioredis
import httpx
import pytest
from prometheus_client.parser import text_string_to_metric_families

from gateshield.core.config import Settings
from gateshield.main import create_app


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _parse_metrics(body: str) -> dict[str, list[tuple[dict[str, str], float]]]:
    parsed: dict[str, list[tuple[dict[str, str], float]]] = {}
    for family in text_string_to_metric_families(body):
        samples = [(dict(sample.labels), float(sample.value)) for sample in family.samples]
        parsed[family.name] = samples
    return parsed


@pytest.mark.anyio
async def test_metrics_endpoint_exposes_prometheus_format_and_request_counts(
    tmp_path: Path,
) -> None:
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'metrics.db').as_posix()}"
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)

    def upstream_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/slow":
            raise httpx.ReadTimeout("timeout", request=request)
        return httpx.Response(200, json={"ok": True})

    upstream_client = httpx.AsyncClient(transport=httpx.MockTransport(upstream_handler))
    settings = Settings(
        app_env="test",
        auth_required=False,
        database_url=db_url,
        upstream_base_url="http://upstream-m.local",
        rate_limit_enabled=True,
        rate_limit_default_requests=2,
        rate_limit_default_window_seconds=60,
        circuit_breaker_enabled=True,
        circuit_breaker_failure_threshold=2,
    )
    app = create_app(settings=settings, http_client=upstream_client, redis_client=redis_client)

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as client:
            r1 = await client.get("/proxy/orders", headers={"X-Client-ID": "m1"})
            r2 = await client.get("/proxy/orders", headers={"X-Client-ID": "m1"})
            r3 = await client.get("/proxy/orders", headers={"X-Client-ID": "m1"})  # 429
            metrics_before_timeout = await client.get("/metrics")
            r4 = await client.get("/proxy/slow", headers={"X-Client-ID": "m2"})  # 504

            metrics_resp = await client.get("/metrics")

        assert r1.status_code == 200
        assert r2.status_code == 200
        assert r3.status_code == 429
        assert r4.status_code == 504
        assert metrics_resp.status_code == 200
        assert "text/plain" in metrics_resp.headers["content-type"]

        families = _parse_metrics(metrics_resp.text)
        assert "gateshield_requests" in families
        assert "gateshield_request_duration_seconds" in families
        assert "gateshield_rate_limit_decisions" in families
        assert "gateshield_upstream_errors" in families
        assert "gateshield_circuit_breaker_state" in families
        assert "gateshield_upstreams_healthy" in families

        req_samples = families["gateshield_requests"]
        ok_sample = [
            val
            for labels, val in req_samples
            if labels.get("route") == "/proxy/orders" and labels.get("status_code") == "200"
        ]
        limited_sample = [
            val
            for labels, val in req_samples
            if labels.get("route") == "/proxy/orders" and labels.get("status_code") == "429"
        ]
        assert ok_sample == [2.0]
        assert limited_sample == [1.0]

        timeout_errors = [
            val
            for labels, val in families["gateshield_upstream_errors"]
            if labels.get("error_type") == "timeout"
        ]
        assert timeout_errors == [1.0]

        cb_gauge = families["gateshield_circuit_breaker_state"][0][1]
        assert cb_gauge == 0.0  # CLOSED (only 1 failure, threshold=2)

        before_families = _parse_metrics(metrics_before_timeout.text)
        assert before_families["gateshield_upstreams_healthy"][0][1] == 1.0

        healthy_gauge = families["gateshield_upstreams_healthy"][0][1]
        assert healthy_gauge == 0.0  # marked unhealthy after ReadTimeout on r4
    finally:
        await upstream_client.aclose()
        await redis_client.aclose()
        await app.state.db_engine.dispose()


@pytest.mark.anyio
async def test_metrics_reflects_open_circuit_breaker_state(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'metrics_cb.db').as_posix()}"
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)

    def failing_upstream(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "down"})

    upstream_client = httpx.AsyncClient(transport=httpx.MockTransport(failing_upstream))
    settings = Settings(
        app_env="test",
        auth_required=False,
        database_url=db_url,
        upstream_base_url="http://upstream-cb.local",
        rate_limit_enabled=False,
        circuit_breaker_enabled=True,
        circuit_breaker_failure_threshold=2,
    )
    app = create_app(settings=settings, http_client=upstream_client, redis_client=redis_client)

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as client:
            await client.get("/proxy/fail")
            await client.get("/proxy/fail")
            metrics_resp = await client.get("/metrics")

        families = _parse_metrics(metrics_resp.text)
        assert families["gateshield_circuit_breaker_state"][0][1] == 2.0  # OPEN
    finally:
        await upstream_client.aclose()
        await redis_client.aclose()
        await app.state.db_engine.dispose()
