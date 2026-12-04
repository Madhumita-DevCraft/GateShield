"""Tests for Day 17 Locust load-test definitions and async concurrency benchmark."""

import ast
import asyncio
import time
from pathlib import Path

import fakeredis.aioredis
import httpx
import numpy as np
import pytest
from prometheus_client.parser import text_string_to_metric_families

from gateshield.core.config import Settings
from gateshield.db.models import Base
from gateshield.main import create_app

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def test_locustfile_syntax_and_tasks() -> None:
    locust_path = ROOT / "load_tests" / "locustfile.py"
    readme_path = ROOT / "load_tests" / "README.md"
    assert locust_path.exists()
    assert readme_path.exists()

    source = locust_path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    class_names = [node.name for node in tree.body if isinstance(node, ast.ClassDef)]
    assert "GatewayTrafficUser" in class_names

    user_cls = next(
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "GatewayTrafficUser"
    )
    method_names = {n.name for n in user_cls.body if isinstance(n, ast.FunctionDef)}
    assert {"proxy_read", "proxy_write", "health_check", "burst_probe"}.issubset(method_names)


@pytest.mark.anyio
async def test_gateway_100_concurrent_requests_benchmark(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'bench.db').as_posix()}"
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)

    def upstream_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": True})

    upstream_client = httpx.AsyncClient(transport=httpx.MockTransport(upstream_handler))
    settings = Settings(
        app_env="test",
        auth_required=False,
        database_url=db_url,
        upstream_base_url="http://upstream-bench.local",
        rate_limit_enabled=True,
        rate_limit_default_requests=3,
        rate_limit_default_window_seconds=60,
        circuit_breaker_enabled=True,
    )
    app = create_app(settings=settings, http_client=upstream_client, redis_client=redis_client)

    async with app.state.db_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as client:
            latencies_ms: list[float] = []

            async def one_call(idx: int) -> int:
                t0 = time.perf_counter()
                resp = await client.get(
                    "/proxy/orders",
                    headers={"X-Client-ID": f"bench-client-{idx % 20}"},
                )
                latencies_ms.append((time.perf_counter() - t0) * 1000.0)
                return resp.status_code

            statuses = await asyncio.gather(*(one_call(i) for i in range(100)))
            metrics_resp = await client.get("/metrics")

        assert len(statuses) == 100
        assert all(code in (200, 429) for code in statuses)
        assert statuses.count(200) == 60  # 20 clients * 3 req/min
        assert statuses.count(429) == 40
        p95_ms = float(np.percentile(latencies_ms, 95))
        assert p95_ms < 10000.0

        total_recorded = 0.0
        for family in text_string_to_metric_families(metrics_resp.text):
            if family.name == "gateshield_requests":
                total_recorded = sum(float(s.value) for s in family.samples)
        assert total_recorded == 100.0
    finally:
        await upstream_client.aclose()
        await redis_client.aclose()
        await app.state.db_engine.dispose()
