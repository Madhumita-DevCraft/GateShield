"""Tests for Day 7 round-robin load balancing, health checks, exclusion, and recovery."""

import httpx
import pytest

from gateshield.core.config import Settings
from gateshield.main import create_app


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _make_multi_upstream_transport(
    healthy_map: dict[str, bool],
    seen_hosts: list[str],
) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        base = f"{request.url.scheme}://{request.url.host}"
        if request.url.port:
            base = f"{base}:{request.url.port}"

        is_up = healthy_map.get(base, False)
        if request.url.path == "/health":
            if not is_up:
                return httpx.Response(503, json={"status": "down"})
            return httpx.Response(200, json={"status": "ok"})

        if not is_up:
            raise httpx.ConnectError("Connection refused", request=request)

        seen_hosts.append(base)
        return httpx.Response(200, json={"upstream": base})

    return httpx.MockTransport(handler)


@pytest.mark.anyio
async def test_round_robin_distributes_across_healthy_instances() -> None:
    healthy_map = {
        "http://up1.local": True,
        "http://up2.local": True,
        "http://up3.local": True,
    }
    seen_hosts: list[str] = []
    transport = _make_multi_upstream_transport(healthy_map, seen_hosts)

    settings = Settings(
        app_env="test",
        upstream_urls=["http://up1.local", "http://up2.local", "http://up3.local"],
        auth_required=False,
        rate_limit_enabled=False,
    )
    async with httpx.AsyncClient(transport=transport) as upstream_client:
        app = create_app(settings=settings, http_client=upstream_client)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as gateway:
            for _ in range(6):
                resp = await gateway.get("/proxy/items")
                assert resp.status_code == 200

    assert seen_hosts == [
        "http://up1.local",
        "http://up2.local",
        "http://up3.local",
        "http://up1.local",
        "http://up2.local",
        "http://up3.local",
    ]


@pytest.mark.anyio
async def test_unhealthy_instance_excluded_and_recovered_after_health_check() -> None:
    healthy_map = {
        "http://up1.local": True,
        "http://up2.local": False,
        "http://up3.local": True,
    }
    seen_hosts: list[str] = []
    transport = _make_multi_upstream_transport(healthy_map, seen_hosts)

    settings = Settings(
        app_env="test",
        upstream_urls=["http://up1.local", "http://up2.local", "http://up3.local"],
        auth_required=False,
        rate_limit_enabled=False,
    )
    async with httpx.AsyncClient(transport=transport) as upstream_client:
        app = create_app(settings=settings, http_client=upstream_client)
        lb = app.state.load_balancer

        # Active health check detects up2 is down
        await lb.check_all(upstream_client)
        assert lb.healthy_count == 2

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as gateway:
            for _ in range(4):
                resp = await gateway.get("/proxy/items")
                assert resp.status_code == 200

        assert seen_hosts == [
            "http://up1.local",
            "http://up3.local",
            "http://up1.local",
            "http://up3.local",
        ]

        # up2 recovers and passes next health check
        seen_hosts.clear()
        healthy_map["http://up2.local"] = True
        await lb.check_all(upstream_client)
        assert lb.healthy_count == 3

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as gateway:
            for _ in range(3):
                resp = await gateway.get("/proxy/items")
                assert resp.status_code == 200

        assert set(seen_hosts) == {"http://up1.local", "http://up2.local", "http://up3.local"}


@pytest.mark.anyio
async def test_no_healthy_upstreams_returns_503() -> None:
    healthy_map = {"http://up1.local": False, "http://up2.local": False}
    seen_hosts: list[str] = []
    transport = _make_multi_upstream_transport(healthy_map, seen_hosts)

    settings = Settings(
        app_env="test",
        upstream_urls=["http://up1.local", "http://up2.local"],
        auth_required=False,
        rate_limit_enabled=False,
        admin_api_key="adm-lb",
    )
    async with httpx.AsyncClient(transport=transport) as upstream_client:
        app = create_app(settings=settings, http_client=upstream_client)
        await app.state.load_balancer.check_all(upstream_client)

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as gateway:
            resp = await gateway.get("/proxy/items", headers={"X-Request-ID": "req-503"})
            admin_resp = await gateway.get(
                "/admin/upstreams",
                headers={"X-Admin-Key": "adm-lb"},
            )

    assert resp.status_code == 503
    assert resp.json()["error"]["status_code"] == 503
    assert resp.json()["error"]["request_id"] == "req-503"
    assert admin_resp.status_code == 200
    assert all(item["healthy"] is False for item in admin_resp.json())
