"""Locust load-testing scenarios for GateShield API Gateway."""

import os
import random

from locust import HttpUser, between, task


class GatewayTrafficUser(HttpUser):
    """Simulates mixed read, write, health, and burst traffic against GateShield."""

    wait_time = between(0.1, 0.5)

    def on_start(self) -> None:
        self.api_key = os.getenv("GATESHIELD_API_KEY", "")
        self.client_id = f"locust-user-{random.randint(1, 20)}"

    def _headers(self) -> dict[str, str]:
        headers = {"X-Client-ID": self.client_id}
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        return headers

    @task(6)
    def proxy_read(self) -> None:
        with self.client.get(
            "/proxy/orders",
            headers=self._headers(),
            name="GET /proxy/orders",
            catch_response=True,
        ) as resp:
            if resp.status_code in (200, 429):
                resp.success()

    @task(2)
    def proxy_write(self) -> None:
        with self.client.post(
            "/proxy/items",
            json={"item": "widget", "qty": 1},
            headers=self._headers(),
            name="POST /proxy/items",
            catch_response=True,
        ) as resp:
            if resp.status_code in (200, 201, 429):
                resp.success()

    @task(1)
    def health_check(self) -> None:
        self.client.get("/health", name="GET /health")

    @task(1)
    def burst_probe(self) -> None:
        for _ in range(5):
            with self.client.get(
                "/proxy/orders",
                headers={"X-Client-ID": "locust-burst-client", **self._headers()},
                name="GET /proxy/orders [burst]",
                catch_response=True,
            ) as resp:
                if resp.status_code in (200, 429):
                    resp.success()
