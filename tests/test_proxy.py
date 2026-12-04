"""Tests for Day 3 reverse proxy: forwarding, headers, timeouts, and failures."""

import httpx
import pytest

from gateshield.core.config import Settings
from gateshield.main import create_app
from gateshield.mock_upstream import mock_app
from gateshield.services.proxy import filter_request_headers


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _make_gateway_client(upstream_client: httpx.AsyncClient) -> httpx.AsyncClient:
    settings = Settings(
        app_env="test",
        upstream_base_url="http://upstream.local",
        auth_required=False,
    )
    app = create_app(settings=settings, http_client=upstream_client)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return httpx.AsyncClient(transport=transport, base_url="http://gateway.local")


@pytest.mark.anyio
async def test_proxy_forwards_get_and_query_params() -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mock_app),
        base_url="http://upstream.local",
    ) as upstream_client:
        async with _make_gateway_client(upstream_client) as gateway:
            response = await gateway.get("/proxy/echo?foo=bar&page=2")

    assert response.status_code == 200
    data = response.json()
    assert data["method"] == "GET"
    assert data["path"] == "/echo"
    assert data["query_params"] == {"foo": "bar", "page": "2"}


@pytest.mark.anyio
async def test_proxy_forwards_post_json_body() -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mock_app),
        base_url="http://upstream.local",
    ) as upstream_client:
        async with _make_gateway_client(upstream_client) as gateway:
            response = await gateway.post(
                "/proxy/echo",
                json={"user": "madhumita", "action": "ping"},
            )

    assert response.status_code == 200
    data = response.json()
    assert data["method"] == "POST"
    assert '"user":"madhumita"' in data["body"].replace(" ", "")


def test_filter_request_headers_strips_hop_by_hop_and_sensitive() -> None:
    filtered = filter_request_headers(
        {
            "Host": "gateway.local",
            "Connection": "close",
            "Keep-Alive": "timeout=5",
            "Proxy-Authorization": "Basic abc",
            "Transfer-Encoding": "chunked",
            "X-API-Key": "secret-key",
            "Authorization": "Bearer secret-token",
            "Cookie": "session=xyz",
            "X-Custom-Client": "allowed-value",
        },
        request_id="req-unit-1",
    )
    lowered = {k.lower(): v for k, v in filtered.items()}
    for blocked in (
        "host",
        "connection",
        "keep-alive",
        "proxy-authorization",
        "transfer-encoding",
        "x-api-key",
        "authorization",
        "cookie",
    ):
        assert blocked not in lowered
    assert lowered["x-custom-client"] == "allowed-value"
    assert lowered["x-request-id"] == "req-unit-1"


@pytest.mark.anyio
async def test_proxy_filters_sensitive_and_hop_by_hop_headers() -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mock_app),
        base_url="http://upstream.local",
    ) as upstream_client:
        async with _make_gateway_client(upstream_client) as gateway:
            response = await gateway.get(
                "/proxy/echo",
                headers={
                    "X-API-Key": "secret-key",
                    "Authorization": "Bearer secret-token",
                    "Cookie": "session=xyz",
                    "Keep-Alive": "timeout=99",
                    "Proxy-Authorization": "Basic abc",
                    "X-Custom-Client": "allowed-value",
                    "X-Request-ID": "req-proxy-hdr",
                },
            )

    assert response.status_code == 200
    upstream_headers = {k.lower(): v for k, v in response.json()["headers"].items()}
    assert "x-api-key" not in upstream_headers
    assert "authorization" not in upstream_headers
    assert "cookie" not in upstream_headers
    assert "keep-alive" not in upstream_headers
    assert "proxy-authorization" not in upstream_headers
    assert upstream_headers["x-custom-client"] == "allowed-value"
    assert upstream_headers["x-request-id"] == "req-proxy-hdr"


@pytest.mark.anyio
async def test_proxy_preserves_upstream_status_code() -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mock_app),
        base_url="http://upstream.local",
    ) as upstream_client:
        async with _make_gateway_client(upstream_client) as gateway:
            response = await gateway.get("/proxy/status/503")

    assert response.status_code == 503
    assert response.text == "upstream status 503"


@pytest.mark.anyio
async def test_proxy_returns_502_when_upstream_unavailable() -> None:
    def fail_connect(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(fail_connect)) as upstream_client:
        async with _make_gateway_client(upstream_client) as gateway:
            response = await gateway.get("/proxy/echo", headers={"X-Request-ID": "req-502"})

    assert response.status_code == 502
    body = response.json()
    assert body["error"]["code"] == "http_error"
    assert body["error"]["status_code"] == 502
    assert body["error"]["request_id"] == "req-502"


@pytest.mark.anyio
async def test_proxy_returns_504_on_upstream_timeout() -> None:
    def fail_timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Timed out", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(fail_timeout)) as upstream_client:
        async with _make_gateway_client(upstream_client) as gateway:
            response = await gateway.get("/proxy/slow", headers={"X-Request-ID": "req-504"})

    assert response.status_code == 504
    body = response.json()
    assert body["error"]["code"] == "http_error"
    assert body["error"]["status_code"] == 504
    assert body["error"]["request_id"] == "req-504"
