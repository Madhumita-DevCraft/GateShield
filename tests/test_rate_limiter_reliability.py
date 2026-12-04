"""Tests for Day 5 rate-limiter reliability: retries, fail policies, recovery, and persistence."""

from pathlib import Path

import fakeredis.aioredis
import httpx
import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from gateshield.core.config import Settings
from gateshield.main import create_app
from gateshield.mock_upstream import mock_app
from gateshield.services.rate_limit_store import RateLimitPolicyStore
from gateshield.services.rate_limiter import RateLimitRule, SlidingWindowRateLimiter


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class _BrokenRedis:
    """Stub Redis client that always fails script execution with ConnectionError."""

    def register_script(self, script: str):
        async def _fail(*args, **kwargs):
            raise RedisConnectionError("Redis connection refused")

        return _fail


class _RecoveringRedis:
    """Stub Redis client that fails N times before delegating to FakeRedis."""

    def __init__(self, failures_before_success: int) -> None:
        self.failures_remaining = failures_before_success
        self._real = fakeredis.aioredis.FakeRedis(decode_responses=True)

    def register_script(self, script: str):
        real_script = self._real.register_script(script)

        async def _run(*args, **kwargs):
            if self.failures_remaining > 0:
                self.failures_remaining -= 1
                raise RedisConnectionError("Transient Redis error")
            return await real_script(*args, **kwargs)

        return _run


@pytest.mark.anyio
async def test_redis_unavailable_fail_open_allows_with_degraded_header(
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = Settings(
        app_env="test",
        upstream_base_url="http://upstream.local",
        auth_required=False,
        rate_limit_enabled=True,
        rate_limit_fail_policy="fail_open",
        rate_limit_redis_retries=0,
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mock_app),
        base_url="http://upstream.local",
    ) as upstream:
        app = create_app(
            settings=settings,
            http_client=upstream,
            redis_client=_BrokenRedis(),  # type: ignore[arg-type]
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as gateway:
            resp = await gateway.get("/proxy/echo", headers={"X-Client-ID": "c1"})

    captured = capsys.readouterr()
    assert resp.status_code == 200
    assert resp.headers["X-RateLimit-Status"] == "degraded-fail-open"
    assert "rate_limiter.redis_unavailable" in captured.err


@pytest.mark.anyio
async def test_redis_unavailable_fail_closed_returns_503() -> None:
    settings = Settings(
        app_env="test",
        upstream_base_url="http://upstream.local",
        auth_required=False,
        rate_limit_enabled=True,
        rate_limit_fail_policy="fail_closed",
        rate_limit_redis_retries=0,
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mock_app),
        base_url="http://upstream.local",
    ) as upstream:
        app = create_app(
            settings=settings,
            http_client=upstream,
            redis_client=_BrokenRedis(),  # type: ignore[arg-type]
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as gateway:
            resp = await gateway.get(
                "/proxy/echo",
                headers={"X-Client-ID": "c1", "X-Request-ID": "req-fc"},
            )

    assert resp.status_code == 503
    assert resp.headers["X-RateLimit-Status"] == "degraded-fail-closed"
    assert resp.json()["error"]["code"] == "rate_limiter_unavailable"
    assert resp.json()["error"]["request_id"] == "req-fc"


@pytest.mark.anyio
async def test_transient_redis_failure_recovers_on_retry() -> None:
    recovering = _RecoveringRedis(failures_before_success=1)
    limiter = SlidingWindowRateLimiter(
        redis_client=recovering,  # type: ignore[arg-type]
        default_rule=RateLimitRule(max_requests=3, window_seconds=60),
        fail_policy="fail_closed",
        max_retries=1,
        retry_delay_seconds=0.0,
    )

    result = await limiter.check("c-retry", "/proxy/echo")
    assert result.allowed is True
    assert result.degraded is False
    assert result.remaining == 2


@pytest.mark.anyio
async def test_redis_restart_recovery_resumes_enforcement() -> None:
    # 2 failures -> 1st call exhausts 1 retry and degrades; 2nd call recovers
    recovering = _RecoveringRedis(failures_before_success=2)
    limiter = SlidingWindowRateLimiter(
        redis_client=recovering,  # type: ignore[arg-type]
        default_rule=RateLimitRule(max_requests=1, window_seconds=60),
        fail_policy="fail_open",
        max_retries=1,
        retry_delay_seconds=0.0,
    )

    during_outage = await limiter.check("c-rec", "/proxy/echo")
    assert during_outage.allowed is True
    assert during_outage.degraded is True

    after_recovery_1 = await limiter.check("c-rec", "/proxy/echo")
    after_recovery_2 = await limiter.check("c-rec", "/proxy/echo")
    assert after_recovery_1.allowed is True
    assert after_recovery_1.degraded is False
    assert after_recovery_2.allowed is False


def test_rate_limit_policy_store_persists_across_restarts(tmp_path: Path) -> None:
    config_file = tmp_path / "rate_limits.json"
    store1 = RateLimitPolicyStore(
        default_rule=RateLimitRule(max_requests=60, window_seconds=60),
        config_path=config_file,
    )
    store1.set_route_rule("/proxy/heavy", max_requests=5, window_seconds=30)

    # Simulate restart with a brand-new store instance reading the same file
    store2 = RateLimitPolicyStore(
        default_rule=RateLimitRule(max_requests=60, window_seconds=60),
        config_path=config_file,
    )
    routes = store2.get_route_rules()
    assert "/proxy/heavy" in routes
    assert routes["/proxy/heavy"] == RateLimitRule(max_requests=5, window_seconds=30)
