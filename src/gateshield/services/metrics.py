"""Prometheus metrics registry and instrumentation helpers for GateShield."""

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)

from gateshield.services.circuit_breaker import CircuitBreaker
from gateshield.services.load_balancer import RoundRobinLoadBalancer

_CB_STATE_VALUES: dict[str, int] = {
    "DISABLED": -1,
    "CLOSED": 0,
    "HALF_OPEN": 1,
    "OPEN": 2,
}


class GatewayMetrics:
    """Encapsulates per-application Prometheus metrics with isolated registry."""

    def __init__(self) -> None:
        self.registry = CollectorRegistry()
        self.requests_total = Counter(
            "gateshield_requests_total",
            "Total HTTP requests handled by the GateShield proxy.",
            labelnames=["method", "route", "status_code"],
            registry=self.registry,
        )
        self.request_duration_seconds = Histogram(
            "gateshield_request_duration_seconds",
            "End-to-end proxy request latency in seconds.",
            labelnames=["method", "route"],
            buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
            registry=self.registry,
        )
        self.rate_limit_decisions_total = Counter(
            "gateshield_rate_limit_decisions_total",
            "Total rate-limiter decisions by outcome.",
            labelnames=["decision"],
            registry=self.registry,
        )
        self.upstream_errors_total = Counter(
            "gateshield_upstream_errors_total",
            "Total upstream errors observed by the reverse proxy.",
            labelnames=["error_type"],
            registry=self.registry,
        )
        self.circuit_breaker_state = Gauge(
            "gateshield_circuit_breaker_state",
            "Current circuit breaker state (-1=DISABLED, 0=CLOSED, 1=HALF_OPEN, 2=OPEN).",
            registry=self.registry,
        )
        self.upstreams_healthy = Gauge(
            "gateshield_upstreams_healthy",
            "Number of upstream instances currently marked healthy.",
            registry=self.registry,
        )
        self.circuit_breaker_state.set(_CB_STATE_VALUES["DISABLED"])
        self.upstreams_healthy.set(0)

    def record_request(
        self,
        *,
        method: str,
        route: str,
        status_code: int,
        duration_seconds: float,
        rate_limit_decision: str,
        circuit_breaker_state: str,
    ) -> None:
        """Record request counter, latency histogram, rate-limit, and breaker state."""
        self.requests_total.labels(
            method=method.upper(),
            route=route,
            status_code=str(status_code),
        ).inc()
        self.request_duration_seconds.labels(
            method=method.upper(),
            route=route,
        ).observe(max(0.0, duration_seconds))
        self.rate_limit_decisions_total.labels(decision=rate_limit_decision).inc()
        self.circuit_breaker_state.set(_CB_STATE_VALUES.get(circuit_breaker_state, -1))

    def record_upstream_error(self, error_type: str) -> None:
        """Increment upstream error counter by category."""
        self.upstream_errors_total.labels(error_type=error_type).inc()

    def update_runtime_gauges(
        self,
        *,
        load_balancer: RoundRobinLoadBalancer | None,
        circuit_breaker: CircuitBreaker | None,
    ) -> None:
        """Refresh runtime gauges from load balancer and circuit breaker state."""
        if load_balancer is not None:
            healthy_count = sum(1 for inst in load_balancer.instances if inst.healthy)
            self.upstreams_healthy.set(healthy_count)
        else:
            self.upstreams_healthy.set(1)

        cb_state = circuit_breaker.state.value if circuit_breaker is not None else "DISABLED"
        self.circuit_breaker_state.set(_CB_STATE_VALUES.get(cb_state, -1))

    def render_latest(self) -> tuple[bytes, str]:
        """Serialize registry metrics in Prometheus text exposition format."""
        return generate_latest(self.registry), CONTENT_TYPE_LATEST
