"""Tests for Day 4 Redis readiness and atomic sliding-window rate limiting."""

import asyncio

import fakeredis.aioredis
import httpx
import pytest

from gateshield.core.config import Settings
from gateshield.main import create_app
from gateshield.mock_upstream import mock_app
from gateshield.services.rate_limiter import RateLimitRule, SlidingWindowRateLimiter


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _make_gateway_client(
    upstream_client: httpx.AsyncClient,
    redis_client: fakeredis.aioredis.FakeRedis,
    default_requests: int = 3,
    default_window: int = 60,
    route_rules: dict[str, dict[str, int]] | None = None,
) -> httpx.AsyncClient:
    settings = Settings(
        app_env="test",
        upstream_base_url="http://upstream.local",
        auth_required=False,
        rate_limit_enabled=True,
        rate_limit_default_requests=default_requests,
        rate_limit_default_window_seconds=default_window,
        rate_limit_routes=route_rules or {},
    )
    app = create_app(
        settings=settings,
        http_client=upstream_client,
        redis_client=redis_client,
    )
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return httpx.AsyncClient(transport=transport, base_url="http://gateway.local")


@pytest.mark.anyio
async def test_readiness_endpoint_reports_redis_status() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    app = create_app(settings=Settings(app_env="test"), redis_client=redis_client)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://gateway.local",
    ) as client:
        ok_resp = await client.get("/health/ready")

    assert ok_resp.status_code == 200
    assert ok_resp.json()["status"] == "ready"
    assert ok_resp.json()["redis"] == "connected"

    app_no_redis = create_app(settings=Settings(app_env="test"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_no_redis, raise_app_exceptions=False),
        base_url="http://gateway.local",
    ) as client:
        fail_resp = await client.get("/health/ready")

    assert fail_resp.status_code == 503
    assert fail_resp.json()["status"] == "degraded"
    assert fail_resp.json()["redis"] == "unavailable"


@pytest.mark.anyio
async def test_requests_within_and_above_limit_return_expected_headers() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mock_app),
        base_url="http://upstream.local",
    ) as upstream:
        async with _make_gateway_client(upstream, redis_client, default_requests=3) as gateway:
            r1 = await gateway.get("/proxy/echo", headers={"X-Client-ID": "client-1"})
            r2 = await gateway.get("/proxy/echo", headers={"X-Client-ID": "client-1"})
            r3 = await gateway.get("/proxy/echo", headers={"X-Client-ID": "client-1"})
            r4 = await gateway.get(
                "/proxy/echo",
                headers={"X-Client-ID": "client-1", "X-Request-ID": "req-429"},
            )

    assert [r1.status_code, r2.status_code, r3.status_code] == [200, 200, 200]
    assert [
        r1.headers["X-RateLimit-Remaining"],
        r2.headers["X-RateLimit-Remaining"],
        r3.headers["X-RateLimit-Remaining"],
    ] == ["2", "1", "0"]
    assert r1.headers["X-RateLimit-Limit"] == "3"

    assert r4.status_code == 429
    assert r4.headers["X-RateLimit-Limit"] == "3"
    assert r4.headers["X-RateLimit-Remaining"] == "0"
    assert int(r4.headers["Retry-After"]) >= 1
    assert r4.json()["error"]["code"] == "rate_limit_exceeded"
    assert r4.json()["error"]["request_id"] == "req-429"


@pytest.mark.anyio
async def test_clients_are_isolated_from_each_other() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mock_app),
        base_url="http://upstream.local",
    ) as upstream:
        async with _make_gateway_client(upstream, redis_client, default_requests=1) as gateway:
            a1 = await gateway.get("/proxy/echo", headers={"X-Client-ID": "client-a"})
            a2 = await gateway.get("/proxy/echo", headers={"X-Client-ID": "client-a"})
            b1 = await gateway.get("/proxy/echo", headers={"X-Client-ID": "client-b"})

    assert a1.status_code == 200
    assert a2.status_code == 429
    assert b1.status_code == 200


@pytest.mark.anyio
async def test_route_specific_limit_overrides_default() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    route_rules = {"/proxy/echo": {"max_requests": 1, "window_seconds": 60}}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mock_app),
        base_url="http://upstream.local",
    ) as upstream:
        async with _make_gateway_client(
            upstream,
            redis_client,
            default_requests=10,
            route_rules=route_rules,
        ) as gateway:
            first = await gateway.get("/proxy/echo", headers={"X-Client-ID": "client-r"})
            second = await gateway.get("/proxy/echo", headers={"X-Client-ID": "client-r"})

    assert first.status_code == 200
    assert first.headers["X-RateLimit-Limit"] == "1"
    assert second.status_code == 429


@pytest.mark.anyio
async def test_sliding_window_expires_old_entries() -> None:
    current_time = 1000.0
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    limiter = SlidingWindowRateLimiter(
        redis_client=redis_client,
        default_rule=RateLimitRule(max_requests=2, window_seconds=10),
        clock=lambda: current_time,
    )

    res1 = await limiter.check("c1", "/proxy/echo")
    current_time += 2.0
    res2 = await limiter.check("c1", "/proxy/echo")
    res3 = await limiter.check("c1", "/proxy/echo")

    assert res1.allowed is True
    assert res2.allowed is True
    assert res3.allowed is False

    # Advance past the first request's 10s window (1000 + 10.1 = 1010.1)
    current_time = 1010.1
    res4 = await limiter.check("c1", "/proxy/echo")
    assert res4.allowed is True
    assert res4.remaining == 0


@pytest.mark.anyio
async def test_concurrent_requests_never_exceed_limit() -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    limiter = SlidingWindowRateLimiter(
        redis_client=redis_client,
        default_rule=RateLimitRule(max_requests=5, window_seconds=60),
    )

    results = await asyncio.gather(
        *(limiter.check("burst-client", "/proxy/echo") for _ in range(20))
    )

    allowed_count = sum(1 for r in results if r.allowed)
    rejected_count = sum(1 for r in results if not r.allowed)
    assert allowed_count == 5
    assert rejected_count == 15
