"""In-memory 3-state circuit breaker with single-probe HALF_OPEN protection."""

import asyncio
import logging
import time
from collections.abc import Callable
from enum import StrEnum
from typing import Any

logger = logging.getLogger("gateshield.circuit_breaker")


class CircuitState(StrEnum):
    """Supported circuit-breaker states."""

    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


class CircuitBreakerOpenError(RuntimeError):
    """Raised when a request is rejected fast by an OPEN or busy HALF_OPEN circuit."""


class CircuitBreaker:
    """Thread/async-safe 3-state circuit breaker (per gateway instance)."""

    def __init__(
        self,
        failure_threshold: int = 5,
        recovery_timeout_seconds: float = 30.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be >= 1")
        if recovery_timeout_seconds <= 0:
            raise ValueError("recovery_timeout_seconds must be > 0")

        self.failure_threshold = failure_threshold
        self.recovery_timeout_seconds = recovery_timeout_seconds
        self._clock = clock or time.monotonic

        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._opened_at: float | None = None
        self._half_open_probe_in_flight = False
        self._lock = asyncio.Lock()

    @property
    def state(self) -> CircuitState:
        """Return the current circuit state."""
        return self._state

    @property
    def failure_count(self) -> int:
        """Return the current consecutive failure count."""
        return self._failure_count

    async def acquire(self) -> CircuitState:
        """Check whether a request may proceed; enforces single-probe HALF_OPEN."""
        async with self._lock:
            if self._state == CircuitState.CLOSED:
                return CircuitState.CLOSED

            if self._state == CircuitState.OPEN:
                elapsed = self._clock() - (self._opened_at or 0.0)
                if elapsed < self.recovery_timeout_seconds:
                    raise CircuitBreakerOpenError("Circuit breaker is OPEN.")
                self._state = CircuitState.HALF_OPEN
                self._half_open_probe_in_flight = True
                logger.info("circuit_breaker.half_open")
                return CircuitState.HALF_OPEN

            # HALF_OPEN: allow only one concurrent probe request
            if self._half_open_probe_in_flight:
                raise CircuitBreakerOpenError("Circuit breaker HALF_OPEN probe is in flight.")
            self._half_open_probe_in_flight = True
            return CircuitState.HALF_OPEN

    async def record_success(self) -> None:
        """Record a successful upstream response and reset/close the circuit."""
        async with self._lock:
            previous = self._state
            self._failure_count = 0
            self._opened_at = None
            self._half_open_probe_in_flight = False
            self._state = CircuitState.CLOSED
            if previous != CircuitState.CLOSED:
                logger.info("circuit_breaker.closed")

    async def record_failure(self) -> None:
        """Record an upstream failure and open the circuit when threshold is reached."""
        async with self._lock:
            self._half_open_probe_in_flight = False
            if self._state == CircuitState.HALF_OPEN:
                self._state = CircuitState.OPEN
                self._opened_at = self._clock()
                logger.warning("circuit_breaker.reopened")
                return

            self._failure_count += 1
            if self._state == CircuitState.CLOSED and self._failure_count >= self.failure_threshold:
                self._state = CircuitState.OPEN
                self._opened_at = self._clock()
                logger.warning(
                    "circuit_breaker.opened",
                    extra={"status_code": 503},
                )

    def status_snapshot(self) -> dict[str, Any]:
        """Return a serializable snapshot of circuit-breaker state."""
        return {
            "state": self._state.value,
            "failure_count": self._failure_count,
            "failure_threshold": self.failure_threshold,
            "recovery_timeout_seconds": self.recovery_timeout_seconds,
            "half_open_probe_in_flight": self._half_open_probe_in_flight,
        }
