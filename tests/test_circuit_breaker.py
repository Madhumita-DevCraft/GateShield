"""Tests for Day 8 3-state circuit breaker, single-probe HALF_OPEN, and proxy integration."""

import asyncio

import httpx
import pytest

from gateshield.core.config import Settings
from gateshield.main import create_app
from gateshield.services.circuit_breaker import (
    CircuitBreaker,
    CircuitBreakerOpenError,
    CircuitState,
)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.anyio
async def test_circuit_breaker_transitions_closed_open_half_open_closed() -> None:
    now = 100.0
    cb = CircuitBreaker(
        failure_threshold=2,
        recovery_timeout_seconds=10.0,
        clock=lambda: now,
    )

    assert cb.state == CircuitState.CLOSED
    await cb.acquire()
    await cb.record_failure()
    assert cb.state == CircuitState.CLOSED

    await cb.acquire()
    await cb.record_failure()
    assert cb.state == CircuitState.OPEN

    # Before recovery timeout: fail fast
    with pytest.raises(CircuitBreakerOpenError):
        await cb.acquire()

    # After recovery timeout: transition to HALF_OPEN
    now = 110.5
    probe_state = await cb.acquire()
    assert probe_state == CircuitState.HALF_OPEN
    assert cb.state == CircuitState.HALF_OPEN

    # Successful probe closes circuit
    await cb.record_success()
    assert cb.state == CircuitState.CLOSED
    assert cb.failure_count == 0


@pytest.mark.anyio
async def test_half_open_probe_failure_reopens_circuit() -> None:
    now = 50.0
    cb = CircuitBreaker(
        failure_threshold=1,
        recovery_timeout_seconds=5.0,
        clock=lambda: now,
    )

    await cb.acquire()
    await cb.record_failure()
    assert cb.state == CircuitState.OPEN

    now = 55.1
    assert await cb.acquire() == CircuitState.HALF_OPEN
    await cb.record_failure()
    assert cb.state == CircuitState.OPEN

    # Timer reset: must wait another 5s
    now = 57.0
    with pytest.raises(CircuitBreakerOpenError):
        await cb.acquire()


@pytest.mark.anyio
async def test_concurrent_half_open_allows_only_single_probe() -> None:
    now = 10.0
    cb = CircuitBreaker(
        failure_threshold=1,
        recovery_timeout_seconds=5.0,
        clock=lambda: now,
    )

    await cb.acquire()
    await cb.record_failure()
    assert cb.state == CircuitState.OPEN

    now = 16.0

    async def try_acquire() -> bool:
        try:
            await cb.acquire()
            return True
        except CircuitBreakerOpenError:
            return False

    results = await asyncio.gather(*(try_acquire() for _ in range(10)))
    assert sum(1 for ok in results if ok) == 1
    assert sum(1 for ok in results if not ok) == 9


@pytest.mark.anyio
async def test_proxy_trips_circuit_and_fails_fast_without_calling_upstream() -> None:
    upstream_calls = 0

    def fail_handler(request: httpx.Request) -> httpx.Response:
        nonlocal upstream_calls
        upstream_calls += 1
        return httpx.Response(500, json={"error": "boom"})

    settings = Settings(
        app_env="test",
        upstream_base_url="http://upstream.local",
        auth_required=False,
        rate_limit_enabled=False,
        admin_api_key="adm-cb",
        circuit_breaker_enabled=True,
        circuit_breaker_failure_threshold=2,
        circuit_breaker_recovery_timeout_seconds=30.0,
    )

    async with httpx.AsyncClient(transport=httpx.MockTransport(fail_handler)) as upstream_client:
        app = create_app(settings=settings, http_client=upstream_client)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as gateway:
            r1 = await gateway.get("/proxy/orders")
            r2 = await gateway.get("/proxy/orders")
            r3 = await gateway.get("/proxy/orders", headers={"X-Request-ID": "req-cb-open"})
            status_resp = await gateway.get(
                "/admin/circuit-breaker",
                headers={"X-Admin-Key": "adm-cb"},
            )

    assert r1.status_code == 500
    assert r2.status_code == 500
    assert r3.status_code == 503
    assert r3.json()["error"]["request_id"] == "req-cb-open"
    assert upstream_calls == 2  # 3rd request never hit upstream!
    assert status_resp.status_code == 200
    assert status_resp.json()["state"] == "OPEN"
