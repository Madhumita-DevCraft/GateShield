"""Tests for Day 2 FastAPI foundation: health, version, config, middleware, and errors."""

import httpx
import pytest
from pydantic import ValidationError

from gateshield.core.config import Settings
from gateshield.main import create_app


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _make_async_client(settings: Settings | None = None) -> httpx.AsyncClient:
    app = create_app(settings=settings or Settings(app_env="test"))
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


@pytest.mark.anyio
async def test_health_endpoint_returns_healthy() -> None:
    async with _make_async_client() as client:
        response = await client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "healthy"
    assert body["service"] == "GateShield"
    assert body["environment"] == "test"
    assert "timestamp" in body
    assert "X-Request-ID" in response.headers


@pytest.mark.anyio
async def test_version_endpoint_returns_metadata() -> None:
    async with _make_async_client(Settings(app_env="staging", app_version="0.1.0")) as client:
        response = await client.get("/version")

    assert response.status_code == 200
    assert response.json() == {
        "service": "GateShield",
        "version": "0.1.0",
        "environment": "staging",
    }


@pytest.mark.anyio
async def test_request_id_is_propagated_when_supplied() -> None:
    async with _make_async_client() as client:
        response = await client.get("/health", headers={"X-Request-ID": "req-abc-123"})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "req-abc-123"


@pytest.mark.anyio
async def test_unknown_route_returns_structured_404() -> None:
    async with _make_async_client() as client:
        response = await client.get("/nonexistent", headers={"X-Request-ID": "req-404"})

    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "http_error"
    assert body["error"]["status_code"] == 404
    assert body["error"]["request_id"] == "req-404"


@pytest.mark.anyio
async def test_validation_error_returns_structured_422() -> None:
    app = create_app(settings=Settings(app_env="test"))

    @app.get("/items/{item_id}")
    async def read_item(item_id: int) -> dict[str, int]:
        return {"item_id": item_id}

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.get("/items/not-an-int", headers={"X-Request-ID": "req-422"})

    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "validation_error"
    assert body["error"]["status_code"] == 422
    assert body["error"]["request_id"] == "req-422"
    assert isinstance(body["error"]["details"], list)


@pytest.mark.anyio
async def test_unhandled_exception_returns_safe_500() -> None:
    app = create_app(settings=Settings(app_env="test"))

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("sensitive internal detail")

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.get("/boom", headers={"X-Request-ID": "req-500"})

    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "internal_error"
    assert body["error"]["status_code"] == 500
    assert body["error"]["request_id"] == "req-500"
    assert "sensitive internal detail" not in response.text


def test_settings_rejects_invalid_port() -> None:
    with pytest.raises(ValidationError):
        Settings(port=70000)
