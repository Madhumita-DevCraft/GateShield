# Architectural Decisions Log (DECISIONS.md)

This document records key architectural and engineering decisions for GateShield, including alternatives considered and trade-offs.

---

## ADR-001: `src/` Package Layout and `pyproject.toml`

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

---

## ADR-007: Atomic Redis Lua Sliding-Window Rate Limiter Over Fixed Window or Non-Atomic Pipelines

- **Date:** 2026-12-05 (Day 4)
- **Status:** Accepted
- **Context:** Fixed-window counters suffer from boundary bursts (2x limit across window edges), while non-atomic Redis pipelines that add a member and later remove it on overflow create race conditions under concurrency.
- **Decision:** Implement the sliding-window log in Redis Sorted Sets (`ZSET`) using a single atomic Lua script (`ZREMRANGEBYSCORE` → `ZCARD` → conditional `ZADD` + `PEXPIRE`).
- **Trade-offs:** Slightly higher Redis memory per active client (`O(N)` timestamps in the window, bounded by `PEXPIRE`) compared to a fixed-window counter (`O(1)`), in exchange for exact sliding-window enforcement and zero race conditions under concurrent bursts.

---

## ADR-008: Configurable Fail-Open vs. Fail-Closed Policy When Redis Is Unavailable

- **Date:** 2026-12-05 (Day 5)
- **Status:** Accepted
- **Context:** A distributed rate limiter depends on Redis. If Redis crashes or suffers a network partition, the gateway must decide whether to allow traffic without rate limiting (`fail_open`) or reject traffic (`fail_closed`).
- **Decision:** Never silently ignore Redis errors. Perform controlled retries (`RATE_LIMIT_REDIS_RETRIES`), log `rate_limiter.redis_unavailable` at `ERROR` level, and apply the configured `RATE_LIMIT_FAIL_POLICY`:
  - `fail_open` (default): Allow requests with `X-RateLimit-Status: degraded-fail-open` — prioritizes **availability** for end users.
  - `fail_closed`: Reject requests with `503 Service Unavailable` and `X-RateLimit-Status: degraded-fail-closed` — prioritizes **upstream protection & security** against unthrottled bursts.
- **Trade-offs:** `fail_open` keeps the API online during Redis maintenance but exposes upstreams to temporary unthrottled traffic; `fail_closed` protects upstreams at the cost of gateway downtime while Redis is unreachable.

---

## ADR-009: HMAC-SHA256 Hashed API Keys and One-Time Plaintext Reveal

- **Date:** 2026-12-05 (Day 6)
- **Status:** Accepted
- **Context:** Storing plaintext API keys allows anyone with database or memory-dump access to impersonate clients. Using slow password hashes like bcrypt on every API gateway request adds 50–100ms of latency per request.
- **Decision:** Generate high-entropy keys (`gs_live_` + `secrets.token_urlsafe(32)`), store only `HMAC-SHA256(API_KEY_HASH_SECRET, raw_key)`, reveal the plaintext key **once** on creation, and verify with `hmac.compare_digest`.
- **Trade-offs:** Because the key itself has 256 bits of CSPRNG entropy, fast HMAC-SHA256 resists brute-force and rainbow-table attacks without adding per-request bcrypt latency, while requiring `API_KEY_HASH_SECRET` to be rotated carefully.

---

## ADR-010: Round-Robin Load Balancing with Combined Active and Passive Health Checks

- **Date:** 2026-12-05 (Day 7)
- **Status:** Accepted
- **Context:** Sending traffic to a dead upstream causes repeated `502`/`504` errors, while waiting solely for a 10-second periodic health check still sends requests to a crashed instance between probes.
- **Decision:** Combine **active** periodic `GET /health` probes (`RoundRobinLoadBalancer.check_all`) with **passive** failure detection (`mark_unhealthy` on `ConnectError`/`TimeoutException`), and only re-enable an instance when an active health check returns `2xx`.
- **Trade-offs:** A single transient timeout temporarily removes an instance until the next health-check interval, prioritizing fast failover over keeping a flaky instance in rotation.

---

## ADR-011: In-Memory Single-Probe Circuit Breaker (Per Gateway Instance)

- **Date:** 2026-12-05 (Day 8)
- **Status:** Accepted
- **Context:** Repeatedly forwarding requests to a failing upstream causes cascading timeouts and retry storms. In `HALF_OPEN`, allowing multiple concurrent probes can overwhelm a recovering service.
- **Decision:** Implement a 3-state (`CLOSED` → `OPEN` → `HALF_OPEN`) circuit breaker in `services/circuit_breaker.py` guarded by `asyncio.Lock` and a single-probe flag (`_half_open_probe_in_flight`).
- **Scope & Trade-offs:** State is stored in-memory per gateway process (not shared across multiple gateway replicas via Redis). This keeps the critical path fast and dependency-free, and is documented honestly as a per-instance breaker.

---

## ADR-012: Async SQLAlchemy 2.0 + Alembic with PostgreSQL Primary and SQLite Local/Test Support

- **Date:** 2026-12-05 (Day 9)
- **Status:** Accepted
- **Context:** GateShield uses PostgreSQL in Docker/production for persistent audit logs, client metadata, and AI records, while local student development and CI unit tests should run fast without requiring an external PostgreSQL daemon for every unit test.
- **Decision:** Use SQLAlchemy 2.0 async ORM (`asyncpg` for PostgreSQL, `aiosqlite` for local/test SQLite) with Alembic async migrations (`alembic/env.py`).
- **Trade-offs:** Standard ORM types and indexes work across both engines, though PostgreSQL-specific features (if added later) must be tested directly against PostgreSQL integration containers.

---

## ADR-013: Non-Blocking Resilient Audit Logging with Strict Credential Exclusion

- **Date:** 2026-12-05 (Day 10)
- **Status:** Accepted
- **Context:** Every proxied request (including `401`, `429`, `502`, `503`, and `504` outcomes) needs an audit trail for debugging, compliance, and downstream anomaly detection, but a database outage must never crash live API traffic or leak client credentials.
- **Decision:** Record audit metadata (`request_id`, `client_id`, `method`, `path`, `upstream_service`, `status_code`, `latency_ms`, `rate_limit_decision`, `circuit_breaker_state`) in a `finally` block via `AuditService.record_request()`. Never store headers (`Authorization`, `X-API-Key`, `Cookie`, `X-Admin-Key`) or request bodies. Catch `SQLAlchemyError` / DB errors, log `audit.db_write_failed` at `ERROR` level, and return the HTTP response normally.
- **Trade-offs:** Under a database outage, individual audit rows are dropped rather than buffered indefinitely in memory, trading audit completeness during DB downtime for bounded gateway memory and high availability.

---

## ADR-014: Isolated Per-App Prometheus CollectorRegistry with Bounded Labels

- **Date:** 2026-12-05 (Day 11)
- **Status:** Accepted
- **Context:** Prometheus's default global `REGISTRY` causes duplicate-metric `ValueError` exceptions when `create_app()` is instantiated multiple times in tests, and unbounded labels (such as `request_id` or `client_id`) cause time-series cardinality explosions.
- **Decision:** Instantiate a dedicated `CollectorRegistry()` per `GatewayMetrics` instance on `app.state.metrics`, and restrict labels to low-cardinality dimensions (`method`, `route`, `status_code`, `decision`, `error_type`). Update runtime gauges (`gateshield_circuit_breaker_state`, `gateshield_upstreams_healthy`) on `/metrics` scrape.
- **Trade-offs:** In multi-worker deployments (`uvicorn --workers N`), each worker process exposes its own `/metrics` counters; production multi-worker setups would aggregate across workers or use Prometheus multiprocess mode.

---

## ADR-015: Provisioned Docker Compose Observability Stack (Non-Root Gateway + Auto-Provisioned Grafana)

- **Date:** 2026-12-05 (Day 12)
- **Status:** Accepted
- **Context:** Running PostgreSQL, Redis, GateShield, Prometheus, and Grafana manually with ad-hoc UI setup is error-prone and hard to reproduce across developer machines.
- **Decision:** Package the gateway in a non-root `python:3.12-slim` `Dockerfile` and orchestrate `postgres`, `redis`, `mock-upstream`, `gateway` (running `alembic upgrade head` before Uvicorn), `prometheus`, and `grafana` in `docker-compose.yml` with file-provisioned datasources and `gateshield-overview.json`.
- **Trade-offs:** Default development credentials (`gateshield`/`admin`) are provided via `${VAR:-default}` fallbacks for local ease of use and must be overridden via `.env` or secret managers in production.

---

## ADR-016: Isolated Isolation Forest Anomaly Detection with Feature Scaling and Explainability

- **Date:** 2026-12-05 (Day 13)
- **Status:** Accepted
- **Context:** Unsupervised traffic anomaly detection must detect abnormal bursts, error spikes, latency regressions, and path-scanning fanout without requiring labeled attack datasets and without touching the synchronous proxy request path.
- **Decision:** Implement time-windowed feature extraction (`ml/features.py`) and a pure-NumPy standardized Isolation Forest + 3.5-sigma out-of-distribution guard (`ml/anomaly_detector.py`) in an isolated `gateshield.ml` package, persisted via `joblib` and accompanied by baseline mean/std reason tags (`elevated_request_count`, `high_error_rate`, `latency_spike`, etc.). This avoids blocked Cython `.pyd` extensions under Windows Application Control while keeping the algorithm exact and portable.
- **Trade-offs:** Isolation Forest assumes the majority of training windows represent normal traffic (`contamination=0.05` by default); if trained during an active outage, baselines would be skewed until retrained on clean traffic.

---

## ADR-017: On-Demand Admin ML Training/Detection Endpoints Isolated from Proxy Path

- **Date:** 2026-12-05 (Day 14)
- **Status:** Accepted
- **Context:** Running ML training or inference inline during `/proxy/*` would couple upstream latency and availability to model execution and violate GateShield's Gateway-First principle.
- **Decision:** Expose protected admin endpoints (`POST /admin/ai/train`, `POST /admin/ai/detect`, `GET /admin/ai/anomalies`) backed by `IntelligenceService` and `anomaly_events` (`alembic` migration `0002_anomaly_events`), controlled by `AI_ENABLED`. When `AI_ENABLED=false`, `/admin/ai/*` returns `503` while `/proxy/*` continues operating normally.
- **Trade-offs:** Anomaly detection runs on demand (or via external cron/scheduler) rather than on every single packet, trading sub-second alerting for zero proxy-path overhead.

---

## ADR-018: Human-in-the-Loop Rate-Limit Policy Recommendations (Never Auto-Apply)

- **Date:** 2026-12-05 (Day 15)
- **Status:** Accepted
- **Context:** Letting an anomaly detector automatically tighten rate limits can cause false-positive self-inflicted outages during legitimate traffic spikes (e.g., product launches or marketing campaigns).
- **Decision:** Store AI-generated rate-limit suggestions in `policy_recommendations` (`0003_policy_recommendations`) with `status="pending"` and a human-readable `rationale`. Active `RateLimitPolicyStore` and `GatewayConfig` rules are updated **only** when an administrator explicitly calls `POST /admin/ai/recommendations/{id}/approve`.
- **Trade-offs:** Requires human review before a tightening rule takes effect, prioritizing production safety and auditability (`reviewed_by`, `reviewed_at`) over autonomous self-throttling.

---

## ADR-019: Read-Only Grounded AI Monitoring Assistant with Deterministic Fallback

- **Date:** 2026-12-05 (Day 16)
- **Status:** Accepted
- **Context:** Operators want natural-language answers about traffic anomalies, latency, errors, and upstream health, without granting an AI assistant any ability to mutate gateway configuration or fail when external LLM APIs are unconfigured.
- **Decision:** Implement `MonitoringAssistantService` (`ml/assistant.py`) as a strictly read-only service (`read_only: true`) reading `AuditService`, `AnomalyEvent`, `PolicyRecommendation`, `CircuitBreaker`, and `RoundRobinLoadBalancer`. It runs locally via grounded telemetry summarization (`grounded_local`) and optionally calls an OpenAI-compatible LLM (`llm_assisted`) with automatic fallback to `grounded_local` on error.
- **Trade-offs:** Without an external LLM configured, answers are template-grounded rather than conversational, guaranteeing zero hallucinated metrics and zero external API dependencies.

---

## ADR-020: Locust Load Suite + In-Process Async Concurrency Benchmark

- **Date:** 2026-12-05 (Day 17)
- **Status:** Accepted
- **Context:** We need both realistic multi-user HTTP load testing against live deployments (Docker Compose / Uvicorn) and fast, deterministic concurrency regression tests in CI without requiring a live server or external Redis/Postgres processes.
- **Decision:** Provide `load_tests/locustfile.py` (`locust` in `dev` extras) for live multi-user benchmarks (treating expected `429` rate-limit responses as successes), paired with an in-process 100-request `asyncio.gather` benchmark in `tests/test_load_benchmark.py` verifying rate-limit accuracy (`60` allowed / `40` denied) and Prometheus counter consistency (`100` recorded).
- **Trade-offs:** In-process SQLite serializes concurrent audit writes (`~2.4s` for 100 simultaneous writes), whereas PostgreSQL in Docker Compose handles concurrent row-level inserts with much lower tail latency.

---

## ADR-021: Automated CI Quality & Security Gates (Ruff + Bandit + Pytest + Compose)

- **Date:** 2026-12-05 (Day 18)
- **Status:** Accepted
- **Context:** Manual linting, security checks, and test runs are easily skipped before PR merges.
- **Decision:** Enforce `ruff check .`, `bandit -r src`, `pytest`, and `docker compose config --quiet` on every push and pull request targeting `main` via `.github/workflows/ci.yml`. Resolve Bandit findings directly in code (e.g., defaulting `Settings.host` to `127.0.0.1` instead of `0.0.0.0` and replacing `assert` statements with explicit `RuntimeError`/fallbacks) rather than suppressing rules with `#nosec`.
- **Trade-offs:** Local development binds `127.0.0.1` by default, while containers explicitly pass `--host 0.0.0.0` in `Dockerfile` / `docker-compose.yml`.

---

## ADR-022: PostgreSQL-Backed API-Key Registry & Multi-Upstream Docker Compose Topology

- **Date:** 2026-12-05 (Post-Release Hardening)
- **Status:** Accepted
- **Context:** An in-memory API-key store loses client credentials across gateway restarts, and a single upstream in `docker-compose.yml` does not demonstrate round-robin load balancing or failover live.
- **Decision:** Persist all API client CRUD and constant-time HMAC-SHA256 verification in `api_clients` via `ApiKeyService` (returning `503` if the DB is unreachable during auth), and run two mock upstream containers (`mock-upstream` + `mock-upstream-2`) in `docker-compose.yml` with `X-Upstream-Instance` response headers and a `3.0s` active health-check interval.
- **Trade-offs:** Every authenticated `/proxy/*` request queries PostgreSQL for the hashed key (can be fronted by a short-TTL Redis cache later if needed).

---

## ADR-023: Containerized Locust Execution & Mixed-Status Load Reporting

- **Date:** 2026-12-05 (Post-Release Hardening)
- **Status:** Accepted
- **Context:** Running `locust` directly on the Windows host failed due to Windows Application Control blocking `gevent`'s `_gevent_clocal` `.pyd` binary, and testing with the default `60 req/60s` rate limit produces a mix of `200` and `429` responses.
- **Decision:** Run `locust==2.32.4` inside a `python:3.12-slim` container on the `gateshield_default` Docker network, report `429` counts separately from server failures, and explicitly document in `README.md` and `load_tests/RESULTS.md` that aggregated latency mixes `/health`, proxied `200`, and `429` responses without claiming maximum throughput.
- **Trade-offs:** Adds a Docker container hop on the same host bridge network, but provides reproducible Linux execution against the real 7-container stack.
