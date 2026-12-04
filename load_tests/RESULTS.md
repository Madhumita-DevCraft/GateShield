# GateShield Load Test Results (Locust)

## Test Environment & Machine Setup
- **Date:** 2026-12-05
- **Host OS:** Microsoft Windows 11 Home Single Language
- **CPU:** AMD Ryzen 3 7320U with Radeon Graphics
- **RAM:** 7.2 GB
- **Target Stack:** 7-container Docker Compose stack (`gateway`, `mock-upstream`, `mock-upstream-2`, `postgres:16-alpine`, `redis:7-alpine`, `prometheus:v2.55.1`, `grafana:11.3.0`)
- **Locust Runner:** `locust==2.32.4` inside `python:3.12-slim` on Docker network `gateshield_default` targeting `http://gateway:8000` (used because Windows Application Control on the host blocks `gevent`'s `_gevent_clocal` `.pyd`)
- **Authentication & Rate Limit Configuration:**
  - `AUTH_REQUIRED=true` with **5** pre-created API keys (`GATESHIELD_API_KEYS`)
  - **Default rate limit preserved (`60` requests / `60s` per client)** — limit was **not** raised for this test

## Workload Parameters
- **Users:** `20` concurrent `GatewayTrafficUser` instances
- **Spawn Rate:** `5` users/second
- **Duration:** `20` seconds (`--run-time 20s`)
- **Task Mix:** `GET /proxy/echo` (weight 6), `POST /proxy/echo` (weight 2), `GET /health` (weight 1), `GET /proxy/echo [burst]` 5x loop (weight 1)

## Measured Results (Aggregated)
| Metric | Measured Value |
|---|---|
| **Total Requests** | `1,052` |
| **Throughput (RPS)** | `64.12 req/s` |
| **Median Latency (p50)** | `22 ms` |
| **p95 Latency** | `120 ms` |
| **Average Latency** | `50 ms` |
| **Min / Max Latency** | `3 ms` / `938 ms` |
| **HTTP `200 OK` Responses** | `369` (`300` proxied + `69` `/health`) |
| **HTTP `429 Too Many Requests` (Expected Rate Limiting)** | `683` |
| **Server / Unexpected Failures (`!= 200/201/429`)** | **`0` (`0.00%`)** |

## Per-Endpoint Breakdown
| Endpoint | Requests | Failures (`!= 200/201/429`) | Median (ms) | p95 (ms) | Avg (ms) | RPS |
|---|---:|---:|---:|---:|---:|---:|
| `GET /health` | `69` | `0 (0.00%)` | `7` | `41` | `24` | `4.21` |
| `GET /proxy/echo` | `501` | `0 (0.00%)` | `25` | `140` | `55` | `30.54` |
| `GET /proxy/echo [burst]` | `337` | `0 (0.00%)` | `21` | `110` | `45` | `20.54` |
| `POST /proxy/echo` | `145` | `0 (0.00%)` | `24` | `140` | `57` | `8.84` |
| **Aggregated** | **`1,052`** | **`0 (0.00%)`** | **`22`** | **`120`** | **`50`** | **`64.12`** |

## Observations
- With 5 API keys and a `60 req/60s` sliding-window limit per client, exactly `300` proxied requests (`5 × 60`) were allowed with `200 OK`, and the remaining `683` burst requests were cleanly throttled with `429 Too Many Requests`.
- Zero `5xx` or unexpected `4xx` errors occurred under 20-user concurrent load.
