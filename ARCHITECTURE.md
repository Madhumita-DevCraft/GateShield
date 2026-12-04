# GateShield Architecture

## System Overview

GateShield separates the **synchronous API gateway** from the **asynchronous AI/ML intelligence layer**. Every core gateway capability (reverse proxy, authentication, rate limiting, load balancing, circuit breaking, audit logging) must function even if the AI layer is disabled or unavailable.

```mermaid
flowchart TD
    Client["Client"] --> GW["GateShield API Gateway (FastAPI / ASGI)"]
    subgraph Gateway["Critical Request Path (No LLM Calls)"]
        RID["RequestIDMiddleware (Day 2)"] --> Auth["Auth Middleware (Day 6)"]
        Auth --> RL["Redis Rate Limiter (Day 4-5)"]
        RL --> LB["Load Balancer + Circuit Breaker (Day 7-8)"]
        LB --> Proxy["HTTPX Reverse Proxy (Day 3)"]
    end
    Proxy --> Upstream["Upstream Backend Services"]
    Gateway --> PG["PostgreSQL Audit Logs (Day 9-10)"]
    Gateway --> Redis["Redis State (Day 4-5)"]

    subgraph Intelligence["Isolated Supporting Systems"]
        Prom["Prometheus & Grafana (Day 11-12)"]
        ML["Isolation Forest Anomaly Detection (Day 13-14)"]
        Rec["Human-in-the-Loop Recommendations (Day 15)"]
        LLM["Read-Only AI Monitoring Assistant (Day 16)"]
    end
```

## Module Layout (`src/gateshield/`)

| Module | Responsibility | Status |
|---|---|---|
| `core/config.py` | Typed `Settings` via `pydantic-settings` and `.env` | Implemented (Day 2) |
| `core/logging.py` | Single-line structured JSON log formatter | Implemented (Day 2) |
| `core/exceptions.py` | Centralized JSON error handlers (HTTP, 422, 500) | Implemented (Day 2) |
| `middleware/request_id.py` | `X-Request-ID` propagation and access timing logs | Implemented (Day 2) |
| `middleware/security_headers.py` | Defensive HTTP security headers on all responses | Implemented (Day 6) |
| `api/system.py` | `/health`, `/health/ready`, `/version`, and `/metrics` endpoints | Implemented (Day 2, 4, 9, 11) |
| `api/admin.py` | Protected `/admin/*` endpoints (clients, upstreams, circuit breaker, audit logs, analytics) | Implemented (Day 6–10) |
| `api/proxy.py` | `/proxy/*` catch-all reverse proxy routes with auth, rate limiting & audit logging | Implemented (Day 3–10) |
| `services/audit.py` | Async `AuditService` for request audit persistence and SQL analytics aggregation | Implemented (Day 10) |
| `services/metrics.py` | Per-app Prometheus `CollectorRegistry` and gateway metrics instrumentation | Implemented (Day 11) |
| `services/auth.py` | CSPRNG API-key generation, HMAC-SHA256 hashing, verification, revocation | Implemented (Day 6) |
| `services/proxy.py` | Async HTTPX reverse proxy, header filtering, timeout/error handling | Implemented (Day 3, 7) |
| `services/load_balancer.py` | Round-robin load balancer and active upstream health checker | Implemented (Day 7) |
| `services/circuit_breaker.py` | In-memory 3-state (`CLOSED`/`OPEN`/`HALF_OPEN`) circuit breaker | Implemented (Day 8) |
| `db/models.py` | SQLAlchemy 2.0 ORM models (`ApiClient`, `GatewayConfig`, `RequestAuditLog`, `AnomalyEvent`, `PolicyRecommendation`) | Implemented (Day 9, 14–15) |
| `db/session.py` | Async SQLAlchemy engine, session factory, and DB health check | Implemented (Day 9) |
| `alembic/` | Database schema migrations (`0001_initial_schema`, `0002_anomaly_events`, `0003_policy_recommendations`) | Implemented (Day 9, 14–15) |
| `services/redis_client.py` | Async Redis client lifecycle and readiness ping | Implemented (Day 4) |
| `services/rate_limiter.py` | Atomic Redis Lua sliding-window rate limiter (`ZSET`), retries & fail policies | Implemented (Day 4–5) |
| `services/rate_limit_store.py` | Persistent JSON-backed rate-limit policy store | Implemented (Day 5) |
| `mock_upstream.py` | Local mock upstream service for development & testing | Implemented (Day 3) |
| `main.py` | `create_app()` FastAPI application factory & lifespan pools | Implemented (Day 2–11) |
| `Dockerfile` / `docker-compose.yml` | Containerized gateway, PostgreSQL, Redis, Prometheus, and Grafana stack | Implemented (Day 12) |
| `observability/` | Prometheus scrape config and Grafana provisioned datasource & dashboard | Implemented (Day 12) |
| `ml/features.py` | Time-windowed traffic feature extraction from audit records | Implemented (Day 13) |
| `ml/anomaly_detector.py` | Isolated NumPy Isolation Forest training, scoring & `joblib` persistence | Implemented (Day 13) |
| `ml/service.py` | Async `IntelligenceService` orchestrating training, scoring & anomaly persistence | Implemented (Day 14) |
| `ml/recommendations.py` | Human-in-the-loop `RecommendationService` for rate-limit proposals & approvals | Implemented (Day 15) |
| `ml/assistant.py` | Read-only `MonitoringAssistantService` grounded in live telemetry | Implemented (Day 16) |
| `load_tests/` | Locust load-test suite (`locustfile.py`, `README.md`) | Implemented (Day 17) |
| `.github/workflows/ci.yml` | GitHub Actions CI pipeline (Ruff, Bandit, Pytest, Docker Compose check) | Implemented (Day 18) |

## Configuration Reference

Environment variables (see `.env.example`):

| Variable | Default | Description |
|---|---|---|
| `APP_NAME` | `GateShield` | Service name returned in health/version payloads |
| `APP_ENV` | `development` | One of `development`, `staging`, `production`, `test` |
| `APP_VERSION` | `0.1.0` | Application version |
| `DEBUG` | `false` | FastAPI debug flag |
| `LOG_LEVEL` | `INFO` | Root logger level (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`) |
| `HOST` | `0.0.0.0` | Bind host for Uvicorn |
| `PORT` | `8000` | Bind port (`1`–`65535`) |
