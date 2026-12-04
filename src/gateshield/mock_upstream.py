"""Local mock upstream service for reverse proxy development and testing."""

import asyncio
import os
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import FastAPI, Request, Response


def _instance_id() -> str:
    return os.getenv("INSTANCE_ID", "mock-upstream-1")


mock_app = FastAPI(title="GateShield Mock Upstream", version="0.1.0")
app = mock_app


@mock_app.middleware("http")
async def add_instance_header(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """Attach X-Upstream-Instance header so callers can identify which backend served it."""
    response = await call_next(request)
    response.headers["X-Upstream-Instance"] = _instance_id()
    return response


@mock_app.get("/health")
async def upstream_health() -> dict[str, str]:
    """Return mock upstream health."""
    return {"status": "ok", "service": "mock-upstream", "instance": _instance_id()}


@mock_app.api_route(
    "/echo",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
)
async def echo(request: Request) -> dict[str, Any]:
    """Echo method, path, query parameters, headers, body, and upstream instance."""
    raw_body = await request.body()
    body_text = raw_body.decode("utf-8", errors="replace") if raw_body else ""
    return {
        "instance": _instance_id(),
        "method": request.method,
        "path": request.url.path,
        "query_params": dict(request.query_params),
        "headers": dict(request.headers),
        "body": body_text,
    }


@mock_app.get("/slow")
async def slow_endpoint(delay: float = 0.5) -> dict[str, float | str]:
    """Simulate a slow upstream response for timeout testing."""
    await asyncio.sleep(delay)
    return {"status": "completed", "delay": delay, "instance": _instance_id()}


@mock_app.get("/status/{code}")
async def custom_status(code: int) -> Response:
    """Return a requested HTTP status code from the upstream."""
    return Response(content=f"upstream status {code}", status_code=code)
