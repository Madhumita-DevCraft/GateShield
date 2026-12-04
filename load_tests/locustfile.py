"""Locust load-testing scenarios for GateShield API Gateway."""

import os
import random
import threading

from locust import HttpUser, between, events, task

_lock = threading.Lock()
_status_counts: dict[int, int] = {}


def _record_status(status_code: int) -> None:
    with _lock:
        _status_counts[status_code] = _status_counts.get(status_code, 0) + 1


@events.quitting.add_listener
def _print_status_breakdown(environment: object, **kwargs: object) -> None:
    with _lock:
        snapshot = dict(sorted(_status_counts.items()))
    total = sum(snapshot.values())
    rate_limited = snapshot.get(429, 0)
    print(
        f"\n[GateShield Locust Summary] total={total} "
        f"status_counts={snapshot} rate_limited_429={rate_limited}"
    )


class GatewayTrafficUser(HttpUser):
    """Simulates mixed read, write, health, and burst traffic against GateShield."""

    wait_time = between(0.1, 0.5)

    def on_start(self) -> None:
        keys_env = os.getenv("GATESHIELD_API_KEYS", "") or os.getenv("GATESHIELD_API_KEY", "")
        keys = [k.strip() for k in keys_env.split(",") if k.strip()]
        self.api_key = random.choice(keys) if keys else ""
        self.client_id = f"locust-user-{random.randint(1, 20)}"

    def _headers(self) -> dict[str, str]:
        headers = {"X-Client-ID": self.client_id}
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        return headers

    @task(6)
    def proxy_read(self) -> None:
        with self.client.get(
            "/proxy/echo",
            headers=self._headers(),
            name="GET /proxy/echo",
            catch_response=True,
        ) as resp:
            _record_status(resp.status_code)
            if resp.status_code in (200, 429):
                resp.success()
            else:
                resp.failure(f"Unexpected status {resp.status_code}")

    @task(2)
    def proxy_write(self) -> None:
        with self.client.post(
            "/proxy/echo",
            json={"item": "widget", "qty": 1},
            headers=self._headers(),
            name="POST /proxy/echo",
            catch_response=True,
        ) as resp:
            _record_status(resp.status_code)
            if resp.status_code in (200, 201, 429):
                resp.success()
            else:
                resp.failure(f"Unexpected status {resp.status_code}")

    @task(1)
    def health_check(self) -> None:
        with self.client.get("/health", name="GET /health", catch_response=True) as resp:
            _record_status(resp.status_code)
            if resp.status_code == 200:
                resp.success()
            else:
                resp.failure(f"Unexpected status {resp.status_code}")

    @task(1)
    def burst_probe(self) -> None:
        for _ in range(5):
            with self.client.get(
                "/proxy/echo",
                headers=self._headers(),
                name="GET /proxy/echo [burst]",
                catch_response=True,
            ) as resp:
                _record_status(resp.status_code)
                if resp.status_code in (200, 429):
                    resp.success()
                else:
                    resp.failure(f"Unexpected status {resp.status_code}")
