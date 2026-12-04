# GateShield

**Smart API Gateway & AI-Powered Traffic Intelligence Platform**

GateShield is a centralized API gateway built with Python and FastAPI, featuring distributed Redis rate limiting, persistent SQLAlchemy/PostgreSQL audit logging, resilience patterns (round-robin load balancing and 3-state circuit breakers), Prometheus/Grafana observability, and an isolated AI/ML traffic intelligence layer (Isolation Forest anomaly detection, human-in-the-loop rate-limit recommendations, and a read-only monitoring assistant).

> **Project Status:** Days 1–21 Complete — Production-Hardened Release (`v0.1.0`).

## Core Architectural Principle

1. **Gateway First:** Reverse proxy, HMAC-SHA256 API-key authentication, Redis sliding-window rate limiting, load balancing, circuit breaking, health checks, and audit logging operate independently of any AI subsystem.
2. **AI as an Isolated Layer:** Anomaly detection, policy recommendations, and the read-only monitoring assistant never sit on the critical `/proxy/*` request path and require explicit human approval before any rate-limit policy changes take effect.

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
docker compose up --build
```

- **Gateway:** `http://localhost:8000` (`/health`, `/health/ready`, `/metrics`, `/docs`)
- **Upstreams (Round-Robin):** `mock-upstream` (`8001`, `mock-upstream-1`) & `mock-upstream-2` (`8002`, `mock-upstream-2`); proxied responses include `X-Upstream-Instance`
- **Prometheus:** `http://localhost:9090`
- **Grafana:** `http://localhost:3000` (default `admin` / `admin`, pre-provisioned `GateShield Gateway Overview` dashboard)

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — System diagram, module map, and configuration reference
- [DECISIONS.md](DECISIONS.md) — Architecture Decision Records (ADR-001 through ADR-021)
- [docs/DAILY_PROGRESS.md](docs/DAILY_PROGRESS.md) — Day-by-day engineering log
- [docs/LEARNING_LOG.md](docs/LEARNING_LOG.md) — Concepts and lessons learned
- [load_tests/README.md](load_tests/README.md) — Locust load-testing guide
