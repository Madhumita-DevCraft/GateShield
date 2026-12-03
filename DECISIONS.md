# Architectural Decisions Log (DECISIONS.md)

This document records key architectural and engineering decisions for GateShield, including alternatives considered and trade-offs.

---

## ADR-001: Independent Implementation Over Code Reuse from Reference Repositories

- **Date:** 2026-12-03 (Day 1)
- **Status:** Accepted
- **Context:** Two GitHub repositories (`rahul-0153/Rate-Limiter` and `PYatiM/APIGATE`) were provided as learning references for API gateway and rate-limiting patterns.
- **Findings:** Upon inspecting both repositories, neither contains a `LICENSE` file or explicit open-source redistribution notice.
- **Decision:** Use both repositories strictly to study high-level architecture and patterns. Implement every GateShield module independently from scratch in a separate repository.
- **Trade-offs:** Writing from scratch takes more effort than adapting existing code, but ensures 100% legal compliance, clean modular structure (`src/gateshield`), and deep understanding of every line of code.

---

## ADR-002: `src/` Package Layout and `pyproject.toml`

- **Date:** 2026-12-03 (Day 1)
- **Status:** Accepted
- **Context:** Python projects can place code at the root (`app/`) or inside `src/<package>/`.
- **Decision:** Use `src/gateshield/` with `pyproject.toml` (PEP 621).
- **Alternatives Considered:** Flat `app/` directory with `requirements.txt`.
- **Trade-offs:** `src/` layout prevents accidental imports from the current working directory during testing and ensures tests run against the installed package. `pyproject.toml` centralizes package metadata, dependencies, Ruff, and Pytest configuration in one file.

---

## ADR-003: FastAPI App Factory (`create_app`) and `pydantic-settings`

- **Date:** 2026-12-03 (Day 2)
- **Status:** Accepted
- **Context:** Global `app = FastAPI()` instances configured at import time make testing with different settings difficult.
- **Decision:** Expose a `create_app(settings: Settings | None = None) -> FastAPI` factory in `src/gateshield/main.py`, alongside a module-level `app = create_app()` for Uvicorn. Configuration is loaded and validated via `pydantic-settings`.
- **Trade-offs:** Slightly more boilerplate than a bare `app = FastAPI()`, but enables isolated test apps with custom settings and clean `dependency_overrides`.

---

## ADR-004: Safe Centralized Error Responses with `X-Request-ID`

- **Date:** 2026-12-03 (Day 2)
- **Status:** Accepted
- **Context:** Unhandled exceptions in an API gateway can leak stack traces or internal hostnames to callers, while inconsistent error payloads make debugging hard.
- **Decision:** Register centralized handlers in `core/exceptions.py` for HTTP exceptions, `RequestValidationError` (422), and unexpected `Exception` (500). All responses include `request_id`, and 500 responses return a generic message while logging full details server-side.
- **Trade-offs:** Callers do not see raw Python tracebacks in 500 responses (even in dev), so operators use `request_id` to look up the structured server log.

---

## ADR-005: HTTPX Connection Pooling via FastAPI Lifespan

- **Date:** 2026-12-03 (Day 3)
- **Status:** Accepted
- **Context:** Creating a new `httpx.AsyncClient` on every incoming request forces a new TCP/TLS handshake per request, hurting latency and exhausting ephemeral ports under load.
- **Decision:** Create a single `httpx.AsyncClient` with configured `Timeout` and `Limits` in FastAPI's `lifespan` context manager, store it on `app.state.http_client`, and close it cleanly on shutdown. Allow injecting a custom `http_client` into `create_app()` for isolated testing.
- **Trade-offs:** Requires careful lifecycle management in tests (resolved via `http_client` injection and lazy fallback in `get_proxy_service`), but gives true connection pooling in production.

---

## ADR-006: Hop-by-Hop and Sensitive Header Filtering

- **Date:** 2026-12-03 (Day 3)
- **Status:** Accepted
- **Context:** Proxying raw client headers directly upstream can break HTTP framing (hop-by-hop headers like `Connection`, `Transfer-Encoding`, `Content-Length`) or leak gateway credentials (`X-API-Key`, `Authorization`, `Cookie`) to downstream services.
- **Decision:** Strip RFC 7230 hop-by-hop headers, `Host`, `Content-Length`, and sensitive credential headers (`X-API-Key`, `Authorization`, `Cookie`) in `filter_request_headers`, while forwarding `X-Request-ID` for end-to-end tracing.
- **Trade-offs:** Downstream services that later need user identity will receive explicit gateway-verified headers rather than raw client API keys.
