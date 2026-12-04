# GateShield Load Testing (Locust)

## Prerequisites
1. Start the GateShield stack (`docker compose up --build` or local Uvicorn + Redis + mock upstream).
2. Export an API key if `AUTH_REQUIRED=true`:
   ```bash
   export GATESHIELD_API_KEY="gs_live_..."
   ```

## Headless Benchmark (50 concurrent users, 30s)
```bash
locust -f load_tests/locustfile.py --headless -u 50 -r 10 --run-time 30s --host http://127.0.0.1:8000
```

## Interactive Web UI
```bash
locust -f load_tests/locustfile.py --host http://127.0.0.1:8000
```
Open `http://127.0.0.1:8089` to monitor RPS, p50/p95/p99 latency, and failure rates.
