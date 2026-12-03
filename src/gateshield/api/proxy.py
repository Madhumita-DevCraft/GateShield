"""Reverse proxy endpoints forwarding `/proxy/*` to the configured upstream."""

from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Request, Response

from gateshield.core.config import Settings, get_settings
from gateshield.services.proxy import ReverseProxyService

router = APIRouter(tags=["proxy"])

PROXY_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"]


def get_proxy_service(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> ReverseProxyService:
    """Resolve the shared HTTPX client from app state and build ReverseProxyService."""
    http_client: httpx.AsyncClient | None = getattr(request.app.state, "http_client", None)
    if http_client is None:
        http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(settings.upstream_timeout_seconds),
            limits=httpx.Limits(
                max_connections=settings.proxy_max_connections,
                max_keepalive_connections=settings.proxy_max_keepalive_connections,
            ),
        )
        request.app.state.http_client = http_client
    return ReverseProxyService(
        http_client=http_client,
        upstream_base_url=settings.upstream_base_url,
    )


ProxyServiceDep = Annotated[ReverseProxyService, Depends(get_proxy_service)]


@router.api_route("/proxy", methods=PROXY_METHODS)
async def proxy_root(request: Request, proxy: ProxyServiceDep) -> Response:
    """Forward `/proxy` to the upstream root path."""
    return await proxy.forward(request, "")


@router.api_route("/proxy/{path:path}", methods=PROXY_METHODS)
async def proxy_path(path: str, request: Request, proxy: ProxyServiceDep) -> Response:
    """Forward `/proxy/{path}` to the upstream service."""
    return await proxy.forward(request, path)
