"""Async reverse proxy service built on HTTPX connection pooling."""

import logging
from collections.abc import Mapping

import httpx
from fastapi import HTTPException, Request, Response, status

logger = logging.getLogger("gateshield.proxy")

HOP_BY_HOP_HEADERS: frozenset[str] = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailers",
        "transfer-encoding",
        "upgrade",
        "host",
        "content-length",
    }
)

SENSITIVE_REQUEST_HEADERS: frozenset[str] = frozenset(
    {
        "x-api-key",
        "authorization",
        "cookie",
    }
)


def filter_request_headers(
    headers: Mapping[str, str],
    request_id: str | None = None,
) -> dict[str, str]:
    """Strip hop-by-hop and sensitive gateway headers before forwarding upstream."""
    blocked = HOP_BY_HOP_HEADERS | SENSITIVE_REQUEST_HEADERS
    forwarded = {
        key: value
        for key, value in headers.items()
        if key.lower() not in blocked
    }
    if request_id:
        forwarded["X-Request-ID"] = request_id
    return forwarded


def filter_response_headers(headers: Mapping[str, str]) -> dict[str, str]:
    """Strip hop-by-hop headers from the upstream response."""
    return {
        key: value
        for key, value in headers.items()
        if key.lower() not in HOP_BY_HOP_HEADERS
    }


class ReverseProxyService:
    """Forwards incoming HTTP requests to an upstream service using a shared HTTPX client."""

    def __init__(self, http_client: httpx.AsyncClient, upstream_base_url: str) -> None:
        self.http_client = http_client
        self.upstream_base_url = upstream_base_url.rstrip("/")

    def build_target_url(self, upstream_path: str) -> str:
        """Build the full upstream URL for a given path."""
        cleaned = upstream_path.lstrip("/")
        return f"{self.upstream_base_url}/{cleaned}" if cleaned else f"{self.upstream_base_url}/"

    async def forward(self, request: Request, upstream_path: str) -> Response:
        """Forward an incoming FastAPI request to the configured upstream service."""
        request_id: str | None = getattr(request.state, "request_id", None)
        target_url = self.build_target_url(upstream_path)
        forwarded_headers = filter_request_headers(request.headers, request_id=request_id)
        body = await request.body()

        try:
            upstream_response = await self.http_client.request(
                method=request.method,
                url=target_url,
                params=request.query_params,
                headers=forwarded_headers,
                content=body,
            )
        except httpx.TimeoutException as exc:
            logger.warning(
                "proxy.upstream_timeout",
                extra={"request_id": request_id, "path": target_url},
            )
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="Upstream service timed out.",
            ) from exc
        except httpx.RequestError as exc:
            logger.warning(
                "proxy.upstream_unavailable",
                extra={"request_id": request_id, "path": target_url},
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Upstream service is unavailable.",
            ) from exc

        response_headers = filter_response_headers(upstream_response.headers)
        return Response(
            content=upstream_response.content,
            status_code=upstream_response.status_code,
            headers=response_headers,
            media_type=upstream_response.headers.get("content-type"),
        )
