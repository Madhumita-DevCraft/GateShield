"""Tests for Day 6 authentication, API-key hashing, revocation, admin guard, and headers."""

import fakeredis.aioredis
import httpx
import pytest

from gateshield.core.config import Settings
from gateshield.main import create_app
from gateshield.mock_upstream import mock_app
from gateshield.services.auth import ApiKeyService, hash_api_key


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _make_secure_app(upstream_client: httpx.AsyncClient, admin_key: str = "adm-secret-123"):
    settings = Settings(
        app_env="test",
        upstream_base_url="http://upstream.local",
        auth_required=True,
        api_key_hash_secret="test-hmac-secret",
        admin_api_key=admin_key,
        rate_limit_enabled=True,
        rate_limit_default_requests=5,
    )
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    return create_app(settings=settings, http_client=upstream_client, redis_client=redis_client)


def test_api_key_is_stored_as_hash_not_plaintext() -> None:
    service = ApiKeyService(hash_secret="hmac-secret")
    record, raw_key = service.create_client("billing-service")

    assert raw_key.startswith("gs_live_")
    assert record.key_hash != raw_key
    assert record.key_hash == hash_api_key(raw_key, "hmac-secret")
    assert service.verify_key(raw_key) is record


@pytest.mark.anyio
async def test_proxy_rejects_missing_and_invalid_credentials() -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mock_app),
        base_url="http://upstream.local",
    ) as upstream:
        app = _make_secure_app(upstream)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as gateway:
            missing = await gateway.get("/proxy/echo")
            invalid = await gateway.get("/proxy/echo", headers={"X-API-Key": "gs_live_wrong"})

    assert missing.status_code == 401
    assert invalid.status_code == 401
    assert missing.json()["error"]["code"] == "http_error"


@pytest.mark.anyio
async def test_admin_create_list_verify_and_revoke_lifecycle(
    capsys: pytest.CaptureFixture[str],
) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mock_app),
        base_url="http://upstream.local",
    ) as upstream:
        app = _make_secure_app(upstream)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as gateway:
            # 1. Create client via admin endpoint
            create_resp = await gateway.post(
                "/admin/clients",
                json={"name": "orders-api"},
                headers={"X-Admin-Key": "adm-secret-123"},
            )
            assert create_resp.status_code == 201
            created = create_resp.json()
            raw_key = created["api_key"]
            client_id = created["client_id"]

            # 2. List clients never exposes plaintext key or key_hash
            list_resp = await gateway.get(
                "/admin/clients",
                headers={"X-Admin-Key": "adm-secret-123"},
            )
            assert list_resp.status_code == 200
            assert raw_key not in list_resp.text
            assert "key_hash" not in list_resp.text

            # 3. Valid key succeeds on proxy and does not leak upstream
            ok_resp = await gateway.get("/proxy/echo", headers={"X-API-Key": raw_key})
            assert ok_resp.status_code == 200
            assert "x-api-key" not in {k.lower() for k in ok_resp.json()["headers"]}

            # 4. Revoke key and verify immediate rejection
            revoke_resp = await gateway.post(
                f"/admin/clients/{client_id}/revoke",
                headers={"X-Admin-Key": "adm-secret-123"},
            )
            assert revoke_resp.status_code == 200
            assert revoke_resp.json()["is_active"] is False

            revoked_proxy_resp = await gateway.get("/proxy/echo", headers={"X-API-Key": raw_key})
            assert revoked_proxy_resp.status_code == 401

    logs = capsys.readouterr().err
    assert raw_key not in logs
    assert "adm-secret-123" not in logs


@pytest.mark.anyio
async def test_admin_endpoints_reject_unauthorized_and_unconfigured() -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mock_app),
        base_url="http://upstream.local",
    ) as upstream:
        app = _make_secure_app(upstream, admin_key="adm-secret-123")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as gateway:
            no_hdr = await gateway.get("/admin/clients")
            wrong_hdr = await gateway.get("/admin/clients", headers={"X-Admin-Key": "wrong"})

        unconfigured_app = _make_secure_app(upstream, admin_key="")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=unconfigured_app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as gateway:
            unconfigured = await gateway.get("/admin/clients", headers={"X-Admin-Key": "anything"})

    assert no_hdr.status_code == 401
    assert wrong_hdr.status_code == 401
    assert unconfigured.status_code == 503


@pytest.mark.anyio
async def test_security_headers_attached_to_responses() -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mock_app),
        base_url="http://upstream.local",
    ) as upstream:
        app = _make_secure_app(upstream)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://gateway.local",
        ) as gateway:
            resp = await gateway.get("/health")

    assert resp.status_code == 200
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert resp.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert resp.headers["Cache-Control"] == "no-store"
