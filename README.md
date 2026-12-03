# GateShield

**Smart API Gateway & AI-Powered Traffic Intelligence Platform**

GateShield is a centralized API gateway built with Python and FastAPI, featuring distributed rate limiting (Redis), persistent audit logging (PostgreSQL), resilience patterns (load balancing and circuit breakers), observability (Prometheus and Grafana), and an isolated AI/ML traffic intelligence layer (Isolation Forest anomaly detection, human-in-the-loop rate-limit recommendations, and a read-only monitoring assistant).

> **Project Status:** Day 2 — Architecture & FastAPI Foundation (completed).

## Core Architectural Principle

1. **Gateway First:** Reverse proxy, authentication, rate limiting, load balancing, circuit breaking, health checks, and audit logging operate independently of any AI subsystem.
2. **AI as an Isolated Layer:** Anomaly detection, recommendations, and the read-only assistant never sit on the critical HTTP request path.

## Tech Stack (Planned)

- **Backend:** Python 3.11+ (3.12 in Docker), FastAPI, Uvicorn, Pydantic, HTTPX, SQLAlchemy 2.0, Alembic
- **Data:** PostgreSQL, Redis
- **AI/ML:** NumPy, Pandas, Scikit-learn (Isolation Forest), Joblib, optional LLM provider
- **Observability:** Prometheus, Grafana, structured logging
- **Testing & DevOps:** Pytest, Locust, Ruff, Bandit, Docker, Docker Compose, GitHub Actions

## Local Setup (Day 2)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
Copy-Item .env.example .env
python -m ruff check .
python -m pytest
uvicorn gateshield.main:app --reload
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for the system diagram and configuration reference.

## Reference Repositories & Attribution

During Day 1, the following public repositories were inspected strictly as **architectural learning references**:
- `https://github.com/rahul-0153/Rate-Limiter`
- `https://github.com/PYatiM/APIGATE`

Neither repository includes a `LICENSE` file; therefore, no code was copied or redistributed. All GateShield code is written independently from scratch.
