# GateShield Learning Log

## Day 1 — Project Setup and Repository Understanding (2026-12-03)

### What I Learned
- **Open-Source Licensing:** A public GitHub repository without a `LICENSE` file does **not** grant permission to copy or redistribute its code (all rights remain reserved by the author). Always check `LICENSE` before reusing code.
- **Python `src/` Layout & `pyproject.toml`:** Placing source code under `src/gateshield/` and installing it in editable mode (`pip install -e ".[dev]"`) ensures Pytest tests the real package rather than relying on `sys.path` accidents.
- **Virtual Environments (`.venv`):** Isolates project dependencies from the global Python installation so different projects don't conflict.
- **Git Branching Discipline:** Never commit directly to `main`. Create a feature branch (`feature/project-foundation`), validate changes with `ruff` and `pytest`, and merge only after checks pass.

### New Concepts
- Virtual environments (`venv`)
- Editable package installs (`pip install -e`)
- `pyproject.toml` (PEP 621)
- Linting (`ruff`) vs Testing (`pytest`)
- Software licensing and attribution

### Commands Learned
- `git clone --depth 1 <url>` — shallow clone a repo to inspect it quickly
- `git init -b main` — initialize a Git repository with `main` as the default branch
- `git checkout -b feature/project-foundation` — create and switch to a feature branch
- `python -m venv .venv` — create an isolated Python virtual environment
- `pip install -e ".[dev]"` — install the package in editable mode with dev dependencies
- `ruff check .` — lint Python code for style and common bugs
- `pytest` — run the automated test suite

### Files Created
- `.gitignore`
- `pyproject.toml`
- `src/gateshield/__init__.py`
- `tests/__init__.py`
- `tests/test_smoke.py`
- `README.md`
- `DECISIONS.md`
- `docs/LEARNING_LOG.md`
- `docs/DAILY_PROGRESS.md`

### What I Can Now Explain Independently
- Why `.venv` and `.env` must be in `.gitignore`.
- Why checking a repository's `LICENSE` file is mandatory before reusing code.
- How `pyproject.toml` configures Ruff and Pytest alongside package dependencies.

---

## Day 2 — Architecture and FastAPI Foundation (2026-12-03)

### What I Learned
- **ASGI & FastAPI:** ASGI (Asynchronous Server Gateway Interface) lets Python servers like Uvicorn handle many concurrent I/O-bound requests (like proxying HTTP calls) without blocking a thread per request.
- **Middleware Pipeline:** Middleware wraps every request before and after route handlers. `RequestIDMiddleware` ensures every request has a unique `X-Request-ID` for tracing and measures latency using `time.perf_counter()`.
- **Dependency Injection (`Depends`):** FastAPI's `Depends(get_settings)` injects validated configuration into route handlers and can be overridden cleanly in tests.
- **Pydantic Settings:** Validates environment variables at startup (e.g., rejecting `port=70000`) so misconfigurations fail fast.
- **Centralized Error Handling:** Returning uniform JSON errors with `request_id` prevents leaking internal stack traces on `500` errors.
- **Windows Sandbox + `asyncio`:** Discovered via `faulthandler` that Python's `asyncio` `ProactorEventLoop` creates a loopback `socketpair()` self-pipe, which is blocked inside restricted sandboxes and must run with loopback allowed.

### Commands Learned
- `uvicorn gateshield.main:app --reload` — run the ASGI server locally
- `python -X faulthandler` — dump Python stack traces on hangs/timeouts

### Files Created / Modified
- `.env.example`, `pyproject.toml`, `README.md`, `ARCHITECTURE.md`, `DECISIONS.md`
- `src/gateshield/core/config.py`, `logging.py`, `exceptions.py`
- `src/gateshield/middleware/request_id.py`
- `src/gateshield/api/system.py`
- `src/gateshield/main.py`
- `tests/test_system.py`

---

## Day 3 — HTTP Proxy Fundamentals (2026-12-03)

### What I Learned
- **Reverse Proxy vs. Regular Endpoint:** A regular endpoint computes a response itself; a reverse proxy receives a client request, translates/filters headers, forwards it to an upstream backend, and relays the upstream's response (or returns `502`/`504` if the upstream fails or times out).
- **Connection Pooling:** Reusing a single `httpx.AsyncClient` stored in `app.state` via FastAPI `lifespan` avoids opening a new TCP connection for every proxied request.
- **Hop-by-Hop Headers:** Headers like `Connection`, `Keep-Alive`, `Transfer-Encoding`, and `Proxy-Authorization` apply only to a single network hop and must be stripped by proxies.
- **Gateway Error Codes:** `502 Bad Gateway` means the upstream was unreachable or returned an invalid network error; `504 Gateway Timeout` means the upstream did not respond before `upstream_timeout_seconds`.

### Files Created / Modified
- `pyproject.toml` (moved `httpx` to runtime `dependencies`)
- `.env.example`, `src/gateshield/core/config.py` (added upstream & pool settings)
- `src/gateshield/services/proxy.py`, `src/gateshield/api/proxy.py`
- `src/gateshield/mock_upstream.py`, `src/gateshield/main.py`
- `tests/test_proxy.py`
- `ARCHITECTURE.md`, `DECISIONS.md`, `README.md`

---

## Day 4 — Redis Foundation and Rate Limiting (2026-12-05)

### What I Learned
- **Redis Sorted Sets (`ZSET`):** Store unique members scored by epoch timestamp (milliseconds), making range pruning (`ZREMRANGEBYSCORE`) and counting (`ZCARD`) fast and natural for sliding windows.
- **Why Atomic Lua Scripts Matter:** Executing `ZREMRANGEBYSCORE` → `ZCARD` → conditional `ZADD` → `PEXPIRE` inside one Lua script guarantees no other client request can interleave mid-check, preventing race conditions under concurrent bursts.
- **Active Key Expiration (`PEXPIRE`):** Setting a TTL equal to the window length ensures inactive client keys are automatically evicted by Redis without memory leaks.
- **Standard Rate-Limit Headers:** `X-RateLimit-Limit`, `X-RateLimit-Remaining`, and `Retry-After` (on `429 Too Many Requests`) tell clients their quota and when to retry.

### Files Created / Modified
- `pyproject.toml`, `.env.example`, `src/gateshield/core/config.py`
- `src/gateshield/services/redis_client.py`, `src/gateshield/services/rate_limiter.py`
- `src/gateshield/api/system.py`, `src/gateshield/api/proxy.py`, `src/gateshield/main.py`
- `tests/test_rate_limiter.py`
- `ARCHITECTURE.md`, `DECISIONS.md`, `README.md`, `docs/DAILY_PROGRESS.md`

---

## Day 5 — Rate-Limiter Reliability (2026-12-05)

### What I Learned
- **Availability vs. Consistency / Security (`fail_open` vs. `fail_closed`):**
  - `fail_open` keeps traffic flowing when Redis is down (high availability, lower protection).
  - `fail_closed` returns `503` when Redis is down (strong upstream protection, lower availability).
- **Never Fail Silently:** Even in `fail_open` mode, GateShield logs an `ERROR` event and emits `X-RateLimit-Status: degraded-fail-open` so operators and monitoring know rate limiting is degraded.
- **Controlled Retries:** Retrying once or twice with a short delay (`50ms`) masks brief Redis blips without causing a retry storm.
- **Configuration Persistence:** `RateLimitPolicyStore` saves and reloads route-level policies across restarts.

### Files Created / Modified
- `.env.example`, `src/gateshield/core/config.py`
- `src/gateshield/services/rate_limit_store.py`, `src/gateshield/services/rate_limiter.py`
- `src/gateshield/api/proxy.py`, `src/gateshield/main.py`
- `tests/test_rate_limiter_reliability.py`
- `ARCHITECTURE.md`, `DECISIONS.md`, `README.md`, `docs/DAILY_PROGRESS.md`

---

## Day 6 — Authentication and API Security (2026-12-05)

### What I Learned
- **Authentication vs. Authorization:** Authentication proves *who* the caller is (`X-API-Key` -> `client_id`); Authorization decides *what* they can access (`X-Admin-Key` required for `/admin/clients`).
- **Never Store Plaintext API Keys:** Keys are generated with `secrets.token_urlsafe(32)` and stored only as `HMAC-SHA256` digests, shown once at creation.
- **Constant-Time Comparison (`hmac.compare_digest`):** Prevents timing side-channel attacks when comparing secrets.
- **Security Response Headers:** `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, and `Cache-Control: no-store` harden every gateway response.

### Files Created / Modified
- `.env.example`, `src/gateshield/core/config.py`
- `src/gateshield/services/auth.py`, `src/gateshield/middleware/security_headers.py`
- `src/gateshield/api/admin.py`, `src/gateshield/api/proxy.py`, `src/gateshield/main.py`
- `tests/test_auth.py` (and updated Day 3–5 proxy test helpers with `auth_required=False`)
- `ARCHITECTURE.md`, `DECISIONS.md`, `README.md`, `docs/DAILY_PROGRESS.md`

---

## Day 7 — Load Balancing (2026-12-05)

### What I Learned
- **Round-Robin Load Balancing:** Cycles evenly across healthy upstream instances (`index = (index + 1) % len(healthy)`), protected by `asyncio.Lock` for concurrency safety.
- **Active vs. Passive Health Checks:** Active checks periodically probe `/health` in the background; passive checks immediately exclude an instance when a real proxied request hits `ConnectError` or `TimeoutException`.
- **Controlled Error When All Upstreams Are Down:** Returns `503 Service Unavailable` (`No healthy upstream instances available.`) instead of crashing or hanging.

### Files Created / Modified
- `.env.example`, `src/gateshield/core/config.py`
- `src/gateshield/services/load_balancer.py`, `src/gateshield/services/proxy.py`
- `src/gateshield/api/proxy.py`, `src/gateshield/api/admin.py`, `src/gateshield/main.py`
- `tests/test_load_balancer.py`
- `ARCHITECTURE.md`, `DECISIONS.md`, `README.md`, `docs/DAILY_PROGRESS.md`

---

## Day 8 — Circuit Breaker (2026-12-05)

### What I Learned
- **Circuit Breaker States:**
  - `CLOSED`: Normal operation; counts consecutive upstream failures (`5xx`, timeout, connection error).
  - `OPEN`: Fails fast with `503` without calling upstream until `recovery_timeout_seconds` elapses.
  - `HALF_OPEN`: Allows **exactly one probe** request; if it succeeds, transitions to `CLOSED`; if it fails, re-opens `OPEN` and resets the timer.
- **Single-Probe Concurrency Protection:** Using `asyncio.Lock` + `_half_open_probe_in_flight` prevents a thundering herd of probes when the recovery timer expires.
- **Honest Scope:** This breaker is **per gateway instance** (in-memory), not distributed across multiple gateway containers.

### Files Created / Modified
- `.env.example`, `src/gateshield/core/config.py`
- `src/gateshield/services/circuit_breaker.py`, `src/gateshield/services/proxy.py`
- `src/gateshield/api/proxy.py`, `src/gateshield/api/admin.py`, `src/gateshield/main.py`
- `tests/test_circuit_breaker.py`
- `ARCHITECTURE.md`, `DECISIONS.md`, `README.md`, `docs/DAILY_PROGRESS.md`

---

## Day 9 — PostgreSQL and SQLAlchemy (2026-12-05)

### What I Learned
- **SQLAlchemy 2.0 Async ORM:** `Mapped[...]` and `mapped_column(...)` give full Python type safety; `async_sessionmaker` manages async transactions without blocking FastAPI's event loop.
- **Keys & Indexes:** Primary keys uniquely identify rows (`id`), foreign keys (`request_audit_logs.client_id -> api_clients.client_id`) enforce referential integrity, and indexes (`request_id`, `path`, `status_code`, `created_at`) keep audit queries fast.
- **Alembic Migrations:** Version-controlled `upgrade()` and `downgrade()` scripts track schema evolution safely.
- **Subtle Bug Fixed:** `logging.config.fileConfig(..., disable_existing_loggers=False)` prevents Alembic from silencing application loggers when invoked in-process.

### Files Created / Modified
- `pyproject.toml`, `.env.example`, `src/gateshield/core/config.py`
- `src/gateshield/db/__init__.py`, `models.py`, `session.py`
- `alembic.ini`, `alembic/env.py`, `alembic/script.py.mako`, `alembic/versions/0001_initial_schema.py`
- `src/gateshield/api/system.py`, `src/gateshield/main.py`
- `tests/test_database.py`
- `ARCHITECTURE.md`, `DECISIONS.md`, `README.md`, `docs/DAILY_PROGRESS.md`

---

## Day 10 — Audit Logging and Analytics (2026-12-05)

### What I Learned
- **`try ... finally` Instrumentation:** Placing `AuditService.record_request()` in a `finally` block inside `_handle_proxy_request` guarantees that rejected requests (`401`, `429`, `503`, `502`, `504`) are audited alongside `200` responses, with accurate end-to-end `latency_ms`.
- **Fail-Safe Observability:** Logging must never take down the critical request path. Catching database errors, logging `audit.db_write_failed` visibly at `ERROR` level, and returning the upstream/gateway response preserves availability.
- **Data Hygiene in Audit Trails:** Audit tables should record operational metadata (`request_id`, `client_id`, `status_code`, `latency_ms`, resilience decisions) and strictly exclude `Authorization`, `X-API-Key`, `Cookie`, and request bodies.
- **SQL Aggregation:** Computing `COUNT`, `AVG`, `MAX`, and `GROUP BY` directly in SQL (`get_analytics_summary`) avoids loading thousands of rows into Python memory.

### Files Created / Modified
- `src/gateshield/services/audit.py`
- `src/gateshield/services/proxy.py`, `src/gateshield/api/proxy.py`, `src/gateshield/api/admin.py`, `src/gateshield/main.py`
- `tests/test_audit_logging.py`
- `ARCHITECTURE.md`, `DECISIONS.md`, `README.md`, `docs/DAILY_PROGRESS.md`

---

## Day 11 — Prometheus Metrics and Observability (2026-12-05)

### What I Learned
- **Prometheus Metric Types:** Counters (`gateshield_requests_total`) only increase and measure rates via `rate()`; Histograms (`gateshield_request_duration_seconds`) bucket latencies for percentiles (`p95`, `p99`); Gauges (`gateshield_upstreams_healthy`, `gateshield_circuit_breaker_state`) represent point-in-time state.
- **Label Cardinality Discipline:** Never put `request_id`, `client_id`, or full query strings into Prometheus labels; high-cardinality labels explode memory and TSDB indexes.
- **Isolated `CollectorRegistry`:** Creating a fresh `CollectorRegistry()` per `create_app()` prevents duplicate-metric registration errors across test runs.

### Files Created / Modified
- `pyproject.toml`, `src/gateshield/services/metrics.py`
- `src/gateshield/api/system.py`, `src/gateshield/api/proxy.py`, `src/gateshield/main.py`
- `tests/test_metrics.py`
- `ARCHITECTURE.md`, `DECISIONS.md`, `README.md`, `docs/DAILY_PROGRESS.md`

---

## Day 12 — Docker Compose and Grafana Observability (2026-12-05)

### What I Learned
- **Container Security & Hygiene:** Running the gateway container as a non-root user (`USER gateshield`) and excluding `.venv`/`.env`/`.git` via `.dockerignore` shrinks the image and reduces blast radius.
- **Healthcheck Ordering (`service_healthy`):** Having `gateway` wait for `postgres` (`pg_isready`) and `redis` (`redis-cli ping`) healthchecks prevents race conditions where migrations run before PostgreSQL accepts connections.
- **Infrastructure-as-Code Provisioning:** Mounting `observability/grafana/provisioning/` and `gateshield-overview.json` means Grafana boots with Prometheus and all 6 GateShield panels pre-configured—zero manual clicking.

### Files Created / Modified
- `Dockerfile`, `.dockerignore`, `docker-compose.yml`
- `observability/prometheus/prometheus.yml`
- `observability/grafana/provisioning/datasources/prometheus.yml`, `dashboards/dashboards.yml`
- `observability/grafana/dashboards/gateshield-overview.json`
- `tests/test_observability_config.py`
- `ARCHITECTURE.md`, `DECISIONS.md`, `README.md`, `docs/DAILY_PROGRESS.md`

---

## Day 13 — Feature Engineering and Isolation Forest Anomaly Detection (2026-12-05)

### What I Learned
- **Time-Windowed Feature Engineering:** Raw audit rows are noisy individually; aggregating per `(window_start, client_id)` into `request_count`, `error_rate`, `rate_limited_ratio`, `avg_latency_ms`, `p95_latency_ms`, and `unique_paths` turns logs into structured ML vectors.
- **Why `StandardScaler` + `IsolationForest`:** Scaling features before tree isolation prevents large-magnitude features (like `latency_ms` in hundreds) from dominating bounded ratios (`0.0`–`1.0`).
- **Explainable Anomaly Reasons:** Comparing flagged windows against training baseline mean + 2*std gives operators human-readable reasons (`elevated_request_count`, `high_error_rate`, `latency_spike`) alongside raw anomaly scores.

### Files Created / Modified
- `pyproject.toml`
- `src/gateshield/ml/__init__.py`, `features.py`, `anomaly_detector.py`
- `tests/test_ml_anomaly_detection.py`
- `ARCHITECTURE.md`, `DECISIONS.md`, `README.md`, `docs/DAILY_PROGRESS.md`

---

## Day 14 — ML Intelligence Endpoints and Anomaly Persistence (2026-12-05)

### What I Learned
- **Schema Evolution with Alembic:** Adding `AnomalyEvent` (`0002_anomaly_events`) on top of `0001_initial_schema` lets production databases upgrade cleanly without dropping existing audit data.
- **Explicit Lifecycle Errors:** Returning `409 Conflict` when `/admin/ai/detect` is called before training, `400 Bad Request` when training data has `< 5` windows, and `503 Service Unavailable` when `AI_ENABLED=false` makes the AI API predictable for operators.
- **Gateway-First Isolation Verified:** Disabling the AI layer (`AI_ENABLED=false`) leaves `/proxy/*` completely unaffected (`200 OK`).

### Files Created / Modified
- `.env.example`, `src/gateshield/core/config.py`
- `src/gateshield/db/models.py`, `alembic/versions/0002_anomaly_events.py`
- `src/gateshield/ml/service.py`, `src/gateshield/api/admin.py`, `src/gateshield/main.py`
- `tests/test_ml_intelligence_api.py`
- `ARCHITECTURE.md`, `DECISIONS.md`, `README.md`, `docs/DAILY_PROGRESS.md`

---

## Day 15 — Human-in-the-Loop Rate-Limit Recommendations (2026-12-05)

### What I Learned
- **Why Human-in-the-Loop Matters:** An anomaly detector cannot distinguish a DDoS burst from a legitimate viral flash sale. Generating `pending` recommendations with a clear `rationale` keeps engineers in control.
- **State Machine Guardrails:** Enforcing `status == "pending"` before approving or rejecting (`409 Conflict` on repeat review) ensures every policy change has an unambiguous audit trail (`reviewed_by`, `reviewed_at`).
- **Dual Persistence:** Approving a recommendation updates both `GatewayConfig` in SQL and `RateLimitPolicyStore` in memory/JSON so the tightened limit takes effect immediately and survives restarts.

### Files Created / Modified
- `src/gateshield/db/models.py`, `alembic/versions/0003_policy_recommendations.py`
- `src/gateshield/ml/recommendations.py`, `src/gateshield/api/admin.py`, `src/gateshield/main.py`
- `tests/test_recommendations.py`
- `ARCHITECTURE.md`, `DECISIONS.md`, `README.md`, `docs/DAILY_PROGRESS.md`

---

## Day 16 — Read-Only AI Monitoring Assistant (2026-12-05)

### What I Learned
- **Grounded Telemetry Over Freeform Guessing:** Collecting structured `evidence` first (`analytics`, `recent_anomalies`, `pending_recommendations`, `circuit_breaker`, `upstreams`) prevents hallucinated numbers and lets operators inspect the exact data behind every answer.
- **Read-Only by Construction:** Giving `MonitoringAssistantService` only read-only dependencies (`AuditService`, read-only SQL `SELECT`s, `status_snapshot()`) guarantees it cannot accidentally mutate rate limits or revoke keys.
- **Graceful LLM Fallback:** Optional LLM integration (`AI_ASSISTANT_LLM_URL`) degrades cleanly to `grounded_local` if no API key is set or if the external endpoint fails.

### Files Created / Modified
- `.env.example`, `src/gateshield/core/config.py`
- `src/gateshield/ml/assistant.py`, `src/gateshield/api/admin.py`, `src/gateshield/main.py`
- `tests/test_monitoring_assistant.py`
- `ARCHITECTURE.md`, `DECISIONS.md`, `README.md`, `docs/DAILY_PROGRESS.md`

---

## Day 17 — Performance and Load Testing (2026-12-05)

### What I Learned
- **Testing Rate-Limited Traffic in Locust:** Using `catch_response=True` lets Locust mark `429 Too Many Requests` as an expected success during burst tests, distinguishing real `5xx` failures from intentional throttling.
- **SQLite vs. PostgreSQL Under Concurrency:** Running a 100-way concurrent burst revealed SQLite's single-writer lock serializing 100 concurrent audit commits (~24ms each, ~2.4s tail), reinforcing why PostgreSQL is the primary production database.
- **Observability Verification Under Load:** Checking `gateshield_requests_total == 100` after a 100-request burst confirms no metrics were dropped under concurrency.

### Files Created / Modified
- `pyproject.toml`
- `load_tests/locustfile.py`, `load_tests/README.md`
- `tests/test_load_benchmark.py`
- `ARCHITECTURE.md`, `DECISIONS.md`, `README.md`, `docs/DAILY_PROGRESS.md`

---

## Day 18 — CI/CD Pipeline and Security Scanning (2026-12-05)

### What I Learned
- **Static Security Analysis with Bandit:** Running `bandit -r src` caught `B104` (`0.0.0.0` default host binding) and `B101` (`assert` statements in production code, which are stripped under `python -O`). Fixing them cleanly eliminated all findings with zero `#nosec` suppressions.
- **Automated PR Gates:** GitHub Actions runs Ruff, Bandit, Pytest, and `docker compose config --quiet` on every PR so regressions cannot silently land on `main`.

### Files Created / Modified
- `pyproject.toml`, `.github/workflows/ci.yml`
- `src/gateshield/core/config.py`, `src/gateshield/ml/anomaly_detector.py`
- `tests/test_ci_security.py`
- `ARCHITECTURE.md`, `DECISIONS.md`, `README.md`, `docs/DAILY_PROGRESS.md`

---

## Days 19–21 — Final Hardening, End-to-End Verification & Portfolio Release (2026-12-05)

### What I Learned
- **End-to-End Verification:** Unit tests prove individual components work in isolation; an end-to-end integration test (`test_full_gateshield_lifecycle_end_to_end`) proves Alembic migrations, API-key issuance/revocation, load balancing, rate limiting, audit logging, Prometheus metrics, Isolation Forest detection, human-in-the-loop approval, and the read-only assistant all compose cleanly.
- **Portfolio-Grade Documentation:** Clear architecture diagrams, honest ADRs (ADR-001 to ADR-021), reproducible Docker Compose setup, and automated CI gates turn a codebase into a production-grade engineering portfolio project.

### Files Created / Modified
- `tests/test_end_to_end_platform.py`
- `README.md`, `docs/DAILY_PROGRESS.md`, `docs/LEARNING_LOG.md`
