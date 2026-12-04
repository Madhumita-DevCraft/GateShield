# GateShield

**Smart API Gateway & AI-Powered Traffic Intelligence Platform**

GateShield is a centralized API gateway built with Python and FastAPI, featuring distributed Redis rate limiting, PostgreSQL-backed API-key authentication and audit logging, resilience patterns (round-robin load balancing and 3-state circuit breakers), Prometheus/Grafana observability, and an isolated traffic intelligence layer (Isolation Forest anomaly detection, human-in-the-loop rate-limit recommendations, and a read-only monitoring assistant).

> **Project Status:** Days 1–21 + Post-Release Hardening Complete (`v0.1.0`).

## Core Architectural Principle

1. **Gateway First:** Reverse proxy, PostgreSQL-backed HMAC-SHA256 API-key authentication, Redis sliding-window rate limiting, round-robin load balancing, circuit breaking, health checks, and audit logging operate independently of any AI subsystem.
2. **AI as an Isolated Layer:** Anomaly detection, policy recommendations, and the read-only monitoring assistant never sit on the critical `/proxy/*` request path and require explicit human approval before any rate-limit policy changes take effect.

## Architecture Overview

```text
Client ─► RequestIDMiddleware ─► SecurityHeadersMiddleware ─► Auth (PostgreSQL HMAC-SHA256)
                                                                       │
                                                                       ▼
Upstreams (mock-upstream:8001, mock-upstream-2:8001) ◄── ReverseProxy + LB + CircuitBreaker ◄── Redis Lua Rate Limiter
                                                                       │
                                                                       ▼ (finally block)
                                                         Prometheus (/metrics) + PostgreSQL Audit Logs
                                                                       │
                                                                       ▼ (out-of-band /admin/ai/*)
                                                  Isolation Forest ─► Pending Recommendations ─► Human Approval
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full Mermaid diagram, module map, and environment variable reference.

## Tech Stack

- **Gateway & API:** Python 3.11+ (`3.12` in Docker), FastAPI, Uvicorn, Pydantic Settings, HTTPX
- **Data & Migrations:** PostgreSQL (`asyncpg`), SQLite (`aiosqlite` for local/test), SQLAlchemy 2.0, Alembic, Redis (`redis.asyncio` + atomic Lua `ZSET`)
- **AI/ML Intelligence:** NumPy (standardized Isolation Forest + 3.5-sigma guard), Joblib, optional OpenAI-compatible LLM with grounded local fallback
- **Observability:** Prometheus (`prometheus-client`), Grafana (auto-provisioned datasource & dashboard), structured JSON logging
- **Testing, Load & Security:** Pytest, Locust, Ruff, Bandit, Docker, Docker Compose, GitHub Actions

## Key Endpoints

| Group | Endpoints | Auth |
|---|---|---|
| System & Metrics | `GET /health`, `GET /health/ready`, `GET /version`, `GET /metrics` | Public |
| Reverse Proxy | `ANY /proxy`, `ANY /proxy/{path}` | `X-API-Key` / `Bearer` |
| Client & Resilience Admin | `POST/GET /admin/clients`, `POST /admin/clients/{id}/revoke`, `GET /admin/upstreams`, `GET /admin/circuit-breaker` | `X-Admin-Key` |
| Audit & Analytics | `GET /admin/audit-logs`, `GET /admin/analytics/summary` | `X-Admin-Key` |
| AI/ML Intelligence | `POST /admin/ai/train`, `POST /admin/ai/detect`, `GET /admin/ai/anomalies` | `X-Admin-Key` |
| Human-in-the-Loop Policies | `POST /admin/ai/recommendations/generate`, `GET /admin/ai/recommendations`, `POST .../{id}/approve`, `POST .../{id}/reject` | `X-Admin-Key` |
| Read-Only Assistant | `POST /admin/ai/assistant/query` | `X-Admin-Key` |

## Quick Start (Local Development)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
Copy-Item .env.example .env
alembic upgrade head
python -m ruff check .
python -m bandit -r src
python -m pytest
uvicorn gateshield.main:app --reload
```

## Quick Start (Docker Compose Observability Stack)

```bash
docker compose up --build -d
```

- **Gateway:** `http://localhost:8000` (`/health`, `/health/ready`, `/metrics`, `/docs`)
- **Upstreams (Round-Robin):** `mock-upstream` (`8001`, `mock-upstream-1`) & `mock-upstream-2` (`8002`, `mock-upstream-2`); proxied responses include `X-Upstream-Instance`
- **Prometheus:** `http://localhost:9090`
- **Grafana:** `http://localhost:3000` (default `admin` / `admin`, pre-provisioned `GateShield Gateway Overview` dashboard)

## Demo Steps (PowerShell)

```powershell
# 1. Register an API client (plaintext key is returned once)
$adm = @{ 'X-Admin-Key' = 'dev-admin-key' }
$client = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/admin/clients `
  -Headers $adm -ContentType 'application/json' -Body '{"name":"demo-app"}'
$hdr = @{ 'X-API-Key' = $client.api_key }

# 2. Send proxied requests (alternates mock-upstream-1 / mock-upstream-2)
1..4 | ForEach-Object {
  $r = Invoke-WebRequest -Uri http://127.0.0.1:8000/proxy/echo -Headers $hdr -UseBasicParsing
  Write-Output "Req $_ -> $($r.Headers['X-Upstream-Instance'])"
}

# 3. Inspect audit logs and read-only AI assistant
Invoke-RestMethod -Uri http://127.0.0.1:8000/admin/audit-logs -Headers $adm
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/admin/ai/assistant/query `
  -Headers $adm -ContentType 'application/json' `
  -Body '{"question":"Summarize gateway health and error rate"}'
```

## Grafana Dashboard

![GateShield Grafana Dashboard](docs/images/grafana-dashboard.png)

## Measured Load Test Results (Locust)

Recorded against the 7-container Docker Compose stack on `Windows 11` (`AMD Ryzen 3 7320U`, `7.2 GB RAM`) with `20` concurrent users over `20s`, `5` API keys, and the default `60 req/60s` rate limit per client (see [load_tests/RESULTS.md](load_tests/RESULTS.md)):

- **Total Requests:** `1,052` (`64.12 req/s`), `0` server/unexpected failures (`0.00%`)
- **Response Breakdown:** Of `1,052` total requests, **`683` were `429` rate-limit responses**, **`300` were proxied `200 OK` responses** (`5 × 60`), and **`69` were `200 OK` `/health` checks**.
- **Measured Latency:** `22 ms` median (`p50`) and `120 ms` `p95` across all `1,052` requests — note that these latency figures **mix** `/health`, proxied `200 OK`, and fast-rejected `429` responses (this run does not represent maximum gateway throughput).

## Known Limitations

- **Per-Instance Circuit Breaker:** `CircuitBreaker` state is held in-memory per gateway process (not shared across replicas via Redis; see [DECISIONS.md](DECISIONS.md) ADR-011).
- **Pure-NumPy Isolation Forest:** Uses a custom standardized NumPy Isolation Forest + `3.5-sigma` guard instead of `scikit-learn` because Windows Application Control blocked `scikit-learn`'s Cython `.pyd` extensions locally.
- **SQLite vs. PostgreSQL in Tests:** Automated unit/integration tests use `aiosqlite` for speed; live persistence, load-balancing, and Locust runs were verified against PostgreSQL 16 in Docker Compose.
- **Host Locust on Windows:** Windows Application Control blocked `gevent`'s `_gevent_clocal` `.pyd` on the host, so Locust ran inside a `python:3.12-slim` container on the `gateshield_default` Docker network.
- **Default Compose Secrets:** `docker-compose.yml` includes development fallback secrets (`dev-admin-key`, `dev-only-hash-secret-change-in-prod`) that must be overridden in production.

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — System diagram, module map, and configuration reference
- [DECISIONS.md](DECISIONS.md) — Architecture Decision Records (ADR-001 through ADR-023)
- [docs/DAILY_PROGRESS.md](docs/DAILY_PROGRESS.md) — Day-by-day engineering log
- [docs/LEARNING_LOG.md](docs/LEARNING_LOG.md) — Concepts and lessons learned
- [load_tests/README.md](load_tests/README.md) & [load_tests/RESULTS.md](load_tests/RESULTS.md) — Locust load-testing guide and measured results
