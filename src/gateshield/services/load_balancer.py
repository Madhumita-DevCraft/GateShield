"""Round-robin load balancer and active upstream health checker."""

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

logger = logging.getLogger("gateshield.load_balancer")


class NoHealthyUpstreamError(RuntimeError):
    """Raised when all configured upstream instances are marked unhealthy."""


@dataclass
class UpstreamInstance:
    """Represents a single upstream backend instance and its health state."""

    url: str
    healthy: bool = True
    consecutive_failures: int = 0
    consecutive_successes: int = 0
    last_checked_at: datetime | None = None


class RoundRobinLoadBalancer:
    """Distributes requests across healthy upstream instances in round-robin order."""

    def __init__(
        self,
        urls: list[str],
        health_check_path: str = "/health",
        health_check_timeout_seconds: float = 2.0,
    ) -> None:
        cleaned_urls = list(dict.fromkeys(url.strip().rstrip("/") for url in urls if url.strip()))
        if not cleaned_urls:
            raise ValueError("At least one upstream URL must be configured.")

        self._instances: list[UpstreamInstance] = [
            UpstreamInstance(url=url) for url in cleaned_urls
        ]
        self._by_url: dict[str, UpstreamInstance] = {
            inst.url: inst for inst in self._instances
        }
        self.health_check_path = (
            health_check_path if health_check_path.startswith("/") else f"/{health_check_path}"
        )
        self.health_check_timeout_seconds = health_check_timeout_seconds
        self._index = 0
        self._lock = asyncio.Lock()

    @property
    def instances(self) -> list[UpstreamInstance]:
        """Return all configured upstream instances."""
        return list(self._instances)

    @property
    def healthy_count(self) -> int:
        """Return the number of currently healthy upstream instances."""
        return sum(1 for inst in self._instances if inst.healthy)

    async def select_upstream(self) -> UpstreamInstance:
        """Return the next healthy upstream instance using round-robin selection."""
        async with self._lock:
            healthy = [inst for inst in self._instances if inst.healthy]
            if not healthy:
                raise NoHealthyUpstreamError("No healthy upstream instances available.")
            chosen = healthy[self._index % len(healthy)]
            self._index = (self._index + 1) % len(healthy)
            return chosen

    def mark_unhealthy(self, url: str) -> None:
        """Mark an upstream instance unhealthy after a failure."""
        inst = self._by_url.get(url.rstrip("/"))
        if inst is None:
            return
        was_healthy = inst.healthy
        inst.healthy = False
        inst.consecutive_failures += 1
        inst.consecutive_successes = 0
        if was_healthy:
            logger.warning("upstream.marked_unhealthy", extra={"path": inst.url})

    def mark_healthy(self, url: str) -> None:
        """Mark an upstream instance healthy after a successful check."""
        inst = self._by_url.get(url.rstrip("/"))
        if inst is None:
            return
        was_healthy = inst.healthy
        inst.healthy = True
        inst.consecutive_failures = 0
        inst.consecutive_successes += 1
        if not was_healthy:
            logger.info("upstream.recovered", extra={"path": inst.url})

    async def check_instance(
        self,
        instance: UpstreamInstance,
        http_client: httpx.AsyncClient,
    ) -> bool:
        """Probe an upstream health endpoint and update its availability."""
        probe_url = f"{instance.url}{self.health_check_path}"
        instance.last_checked_at = datetime.now(UTC)
        try:
            response = await http_client.get(
                probe_url,
                timeout=self.health_check_timeout_seconds,
            )
            if 200 <= response.status_code < 300:
                self.mark_healthy(instance.url)
                return True
        except httpx.HTTPError:
            pass

        self.mark_unhealthy(instance.url)
        return False

    async def check_all(self, http_client: httpx.AsyncClient) -> list[bool]:
        """Concurrently health-check all configured upstream instances."""
        return list(
            await asyncio.gather(
                *(self.check_instance(inst, http_client) for inst in self._instances)
            )
        )

    def status_snapshot(self) -> list[dict[str, Any]]:
        """Return a serializable health snapshot of all upstream instances."""
        return [
            {
                "url": inst.url,
                "healthy": inst.healthy,
                "consecutive_failures": inst.consecutive_failures,
                "consecutive_successes": inst.consecutive_successes,
                "last_checked_at": (
                    inst.last_checked_at.isoformat() if inst.last_checked_at else None
                ),
            }
            for inst in self._instances
        ]
