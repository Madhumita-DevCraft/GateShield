"""Tests for API-key generation, DB persistence, revocation, admin guard, and error handling."""

from pathlib import Path

import fakeredis.aioredis
import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from gateshield.core.config import Settings
from gateshield.db.models import Base, RequestAuditLog
from gateshield.db.session import create_async_engine_and_session
from gateshield.main import create_app
from gateshield.mock_upstream import mock_app
from gateshield.services.auth import ApiKeyService, hash_api_key


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def _make_secure_app(
    upstream_client: httpx.AsyncClient,
    db_url: str,
    admin_key: str = "adm-secret-123",
    hash_secret: str = "test-hmac-secret",
):
    settings = Settings(
        app_env="test",
        database_url=db_url,
        upstream_base_url="http://upstream.local",
        auth_required=True,
        api_key_hash_secret=hash_secret,
        admin_api_key=admin_key,
        rate_limit_enabled=True,
        rate_limit_default_requests=10,
    )
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    app = create_app(settings=settings, http_client=upstream_client, redis_client=redis_client)
    async with app.state.db_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return app, redis_client


@pytest.mark.anyio
async def test_api_key_is_stored_as_hash_not_plaintext(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'hash.db').as_posix()}"
    engine, session_factory = create_async_engine_and_session(db_url)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        service = ApiKeyService(hash_secret="hmac-secret", session_factory=session_factory)
        record, raw_key = await service.create_client("billing-service")

        assert raw_key.startswith("gs_live_")
        assert record.key_hash != raw_key
        assert record.key_hash == hash_api_key(raw_key, "hmac-secret")
        verified = await service.verify_key(raw_key)
        assert verified is not None
        assert verified.client_id == record.client_id
    finally:
        await engine.dispose()


@pytest.mark.anyio
async def test_proxy_rejects_missing_and_invalid_credentials(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'reject.db').as_posix()}"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mock_app),
        base_url="http://upstream.local",
    ) as upstream:
        app, redis_client = await _make_secure_app(upstream, db_url)
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                base_url="http://gateway.local",
            ) as gateway:
                missing = await gateway.get("/proxy/echo")
                invalid = await gateway.get(
                    "/proxy/echo",
                    headers={"X-API-Key": "gs_live_wrong"},
                )
        finally:
            await redis_client.aclose()
            await app.state.db_engine.dispose()

    assert missing.status_code == 401
    assert invalid.status_code == 401
    assert missing.json()["error"]["code"] == "http_error"


@pytest.mark.anyio
async def test_admin_create_list_verify_and_revoke_lifecycle(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'lifecycle.db').as_posix()}"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mock_app),
        base_url="http://upstream.local",
    ) as upstream:
        app, redis_client = await _make_secure_app(upstream, db_url)
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                base_url="http://gateway.local",
            ) as gateway:
                create_resp = await gateway.post(
                    "/admin/clients",
                    json={"name": "orders-api"},
                    headers={"X-Admin-Key": "adm-secret-123"},
                )
                assert create_resp.status_code == 201
                created = create_resp.json()
                raw_key = created["api_key"]
                client_id = created["client_id"]

                list_resp = await gateway.get(
                    "/admin/clients",
                    headers={"X-Admin-Key": "adm-secret-123"},
                )
                assert list_resp.status_code == 200
                assert raw_key not in list_resp.text
                assert "key_hash" not in list_resp.text

                ok_resp = await gateway.get("/proxy/echo", headers={"X-API-Key": raw_key})
                assert ok_resp.status_code == 200
                assert "x-api-key" not in {k.lower() for k in ok_resp.json()["headers"]}

                revoke_resp = await gateway.post(
                    f"/admin/clients/{client_id}/revoke",
                    headers={"X-Admin-Key": "adm-secret-123"},
                )
                assert revoke_resp.status_code == 200
                assert revoke_resp.json()["is_active"] is False

                revoked_proxy_resp = await gateway.get(
                    "/proxy/echo",
                    headers={"X-API-Key": raw_key},
                )
                assert revoked_proxy_resp.status_code == 401
        finally:
            await redis_client.aclose()
            await app.state.db_engine.dispose()

    logs = capsys.readouterr().err
    assert raw_key not in logs
    assert "adm-secret-123" not in logs


@pytest.mark.anyio
async def test_api_key_persists_across_app_restart_and_links_audit_logs(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'restart.db').as_posix()}"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mock_app),
        base_url="http://upstream.local",
    ) as upstream:
        app1, redis1 = await _make_secure_app(upstream, db_url)
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app1, raise_app_exceptions=False),
                base_url="http://gateway.local",
            ) as gateway1:
                create_resp = await gateway1.post(
                    "/admin/clients",
                    json={"name": "persistent-client"},
                    headers={"X-Admin-Key": "adm-secret-123"},
                )
                assert create_resp.status_code == 201
                raw_key = create_resp.json()["api_key"]
                client_id = create_resp.json()["client_id"]
        finally:
            await redis1.aclose()
            await app1.state.db_engine.dispose()

        # Recreate brand-new FastAPI app pointing to the same database and HMAC secret
        app2, redis2 = await _make_secure_app(upstream, db_url)
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app2, raise_app_exceptions=False),
                base_url="http://gateway.local",
            ) as gateway2:
                proxy_resp = await gateway2.get(
                    "/proxy/echo",
                    headers={"X-API-Key": raw_key, "X-Request-ID": "req-restart-1"},
                )
                assert proxy_resp.status_code == 200

            async with app2.state.db_session_factory() as session:
                audit = await session.scalar(
                    select(RequestAuditLog).where(RequestAuditLog.request_id == "req-restart-1")
                )
                assert audit is not None
                assert audit.client_id == client_id
        finally:
            await redis2.aclose()
            await app2.state.db_engine.dispose()


@pytest.mark.anyio
async def test_revoked_key_stays_rejected_after_app_restart(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'revoked_restart.db').as_posix()}"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mock_app),
        base_url="http://upstream.local",
    ) as upstream:
        app1, redis1 = await _make_secure_app(upstream, db_url)
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app1, raise_app_exceptions=False),
                base_url="http://gateway.local",
            ) as gateway1:
                created = (
                    await gateway1.post(
                        "/admin/clients",
                        json={"name": "revoke-me"},
                        headers={"X-Admin-Key": "adm-secret-123"},
                    )
                ).json()
                raw_key = created["api_key"]
                client_id = created["client_id"]
                revoke_resp = await gateway1.post(
                    f"/admin/clients/{client_id}/revoke",
                    headers={"X-Admin-Key": "adm-secret-123"},
                )
                assert revoke_resp.status_code == 200
        finally:
            await redis1.aclose()
            await app1.state.db_engine.dispose()

        app2, redis2 = await _make_secure_app(upstream, db_url)
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app2, raise_app_exceptions=False),
                base_url="http://gateway.local",
            ) as gateway2:
                resp = await gateway2.get("/proxy/echo", headers={"X-API-Key": raw_key})
                assert resp.status_code == 401
        finally:
            await redis2.aclose()
            await app2.state.db_engine.dispose()


@pytest.mark.anyio
async def test_database_failure_during_auth_rejects_safely_with_503(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'db_down.db').as_posix()}"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mock_app),
        base_url="http://upstream.local",
    ) as upstream:
        app, redis_client = await _make_secure_app(upstream, db_url)

        class BrokenSessionContext:
            async def __aenter__(self) -> None:
                raise OperationalError("SELECT", {}, Exception("connection refused"))

            async def __aexit__(self, exc_type: object, exc: object, tb: object) -> None:
                return None

        app.state.auth_service._session_factory = lambda: BrokenSessionContext()
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                base_url="http://gateway.local",
            ) as gateway:
                resp = await gateway.get("/proxy/echo", headers={"X-API-Key": "gs_live_any"})
        finally:
            await redis_client.aclose()
            await app.state.db_engine.dispose()

    assert resp.status_code == 503
    assert resp.json()["error"]["message"] == "Authentication service temporarily unavailable."
    assert "auth.db_unavailable" in capsys.readouterr().err


@pytest.mark.anyio
async def test_admin_endpoints_reject_unauthorized_and_unconfigured(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'adm_reject.db').as_posix()}"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mock_app),
        base_url="http://upstream.local",
    ) as upstream:
        app, redis1 = await _make_secure_app(upstream, db_url, admin_key="adm-secret-123")
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                base_url="http://gateway.local",
            ) as gateway:
                no_hdr = await gateway.get("/admin/clients")
                wrong_hdr = await gateway.get("/admin/clients", headers={"X-Admin-Key": "wrong"})
        finally:
            await redis1.aclose()
            await app.state.db_engine.dispose()

        unconfigured_app, redis2 = await _make_secure_app(upstream, db_url, admin_key="")
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=unconfigured_app, raise_app_exceptions=False),
                base_url="http://gateway.local",
            ) as gateway:
                unconfigured = await gateway.get(
                    "/admin/clients",
                    headers={"X-Admin-Key": "anything"},
                )
        finally:
            await redis2.aclose()
            await unconfigured_app.state.db_engine.dispose()

    assert no_hdr.status_code == 401
    assert wrong_hdr.status_code == 401
    assert unconfigured.status_code == 503


@pytest.mark.anyio
async def test_security_headers_attached_to_responses(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'headers.db').as_posix()}"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mock_app),
        base_url="http://upstream.local",
    ) as upstream:
        app, redis_client = await _make_secure_app(upstream, db_url)
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                base_url="http://gateway.local",
            ) as gateway:
                resp = await gateway.get("/health")
        finally:
            await redis_client.aclose()
            await app.state.db_engine.dispose()

    assert resp.status_code == 200
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert resp.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert resp.headers["Cache-Control"] == "no-store"
