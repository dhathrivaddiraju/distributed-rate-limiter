# Gatekeeper — Distributed Multi-Tenant API Rate Limiter

A production-grade distributed API rate limiter built with **FastAPI**, **Redis Lua scripts**, **PostgreSQL**, and a real-time **React** observability dashboard.

![Gatekeeper Live Telemetry Demo](docs/demo.gif)

---

## Why Gatekeeper?

When running multiple stateless API replicas behind a load balancer, per-process memory counters fail because callers can multiply their quota across instances. Gatekeeper centralizes quota enforcement in **Redis** using **atomic Lua scripts (`EVALSHA`)**, keeps durable tenant policies, audit logs, and breach alerts in **PostgreSQL**, and streams real-time metrics to an operations dashboard via **Server-Sent Events (SSE)**.

### Key Capabilities & Engineering Highlights

- **Two Atomic Redis Lua Algorithms**:
  - **Token Bucket (`token_bucket.lua`)**: Redis Hash storing fractional `tokens` and `last_refill`, allowing controlled traffic bursts while enforcing a steady average refill rate.
  - **Sliding Window Log (`sliding_window.lua`)**: Redis Sorted Set (`ZSET`) with `ZREMRANGEBYSCORE` + `ZCARD` + `ZADD` and unique per-request nonces to prevent sub-millisecond member collisions and eliminate fixed-window boundary spikes.
- **Zero Distributed Clock Skew**: Both Lua scripts read Redis server `TIME` directly inside Redis rather than relying on API pod wall clocks.
- **`SCRIPT LOAD` + `EVALSHA` + `NOSCRIPT` Auto-Recovery**: Scripts are preloaded on startup and automatically reloaded if Redis restarts or flushes its script cache.
- **Two-Tier Rule Cache (`L1` Memory TTL + `L2` Redis JSON)**: Hot-path requests resolve tenant quotas without hitting PostgreSQL, with instant cache invalidation on tenant/rule CRUD mutations or API key rotation.
- **Endpoint Pattern Precedence**: Supports exact path matches (`/api/v1/gateway/infer`), longest prefix wildcards (`/api/v1/gateway/*`), and global (`*`) fallbacks per tenant.
- **Non-Blocking Batched Breach Auditing & Alerting**: HTTP `429` rejections enqueue breach records in memory and flush them in batches to PostgreSQL, evaluating configurable **N-blocks-in-M-minutes** alert rules with dashboard banners and async webhook notifications.
- **Redis Outage Circuit Breaker + Configurable Failure Mode**: Defaults to `fail_open` for high API availability, with per-rule `fail_closed` overrides for expensive/sensitive endpoints (e.g., LLM inference or billing).

---

## Architecture

```mermaid
flowchart LR
    C[API Clients / Tenants] -->|X-API-Key / Bearer| MW[FastAPI Pure-ASGI RateLimitMiddleware]

    subgraph Hot Path
        MW -->|1. Lookup Rule| L1[L1 In-Memory TTL Cache]
        L1 -->|Miss| L2[L2 Redis JSON Cache]
        L2 -->|Miss| PG[(PostgreSQL)]
        MW -->|2. EVALSHA Lua| RD[(Redis 7 Cluster / Node)]
        RD -->|Allowed 200 + X-RateLimit-*| UP[Upstream Gateway Routes]
        RD -->|Blocked 429 + Retry-After| C
    end

    subgraph Async Telemetry & Durability
        MW -->|Non-blocking Queue| BQ[Batched Breach Worker]
        BQ -->|Batch Insert| PG
        BQ -->|N blocks in M min| AL[Alert Engine + Webhook]
        MW -->|Pipeline Counters| MS[Redis Metrics + SSE Hub]
        MS -->|Live Stream| UI[React Dashboard]
    end
```

---

## Algorithm Comparison

| Algorithm | Redis Data Structure | Best For | Trade-off |
|---|---|---|---|
| **Token Bucket** | `HASH` (`tokens`, `last_refill`) | Allowing short, legitimate bursts while capping sustained rate | $O(1)$ memory per key; fractional refill rate |
| **Sliding Window Log** | `ZSET` (score = timestamp ms) | Strict, smooth quotas with zero boundary spikes | $O(N)$ memory proportional to active window limit |

---

## Redis Outage Failure Mode Policy

Gatekeeper uses **`fail_open` as the global default** (`DEFAULT_FAILURE_MODE=fail_open`), protected by a **Redis Circuit Breaker**:
- After 3 consecutive Redis errors, the circuit opens for 10 seconds so requests bypass Redis wait timeouts and fail-open in `<1 ms`, attaching `X-RateLimit-Status: degraded-fail-open`.
- Sensitive endpoints (such as `/api/v1/gateway/infer` or strict abuse rules) can override `failure_mode: "fail_closed"` per rule to return `HTTP 429` (`degraded-fail-closed`) and protect costly downstream services when Redis is unreachable.

---

## Measured Benchmark Results

All metrics below were measured directly with `loadtest/benchmark.py` against a live local `uvicorn` FastAPI server (`USE_FAKE_REDIS=true` with real `lupa` Lua execution and SQLite WAL persistence; multi-tenant mix of steady Enterprise, bursty Pro, and sustained abusive flood traffic):

### 1. Throughput & Abuse Blocking (1,820 Concurrent Requests)

| Mode | Total Requests | Allowed (200) | Blocked (429) | Throughput (RPS) | Projected Daily Capacity | Abusive Tenant Block Rate |
|---|---:|---:|---:|---:|---:|---:|
| **Limiter OFF (Baseline)** | 1,820 | 1,820 | 0 | 459.59 req/s | 39,708,576 req/day | 0.0% |
| **Limiter ON (Enforced)** | 1,820 | 835 | 985 | 480.69 req/s | **41,531,616 req/day** | **97.5%** (780 / 800 blocked) |

### 2. Per-Tenant Enforcement Breakdown (Limiter ON)

| Tenant Profile | Pattern | Algorithm | Total | Allowed | Blocked | Block Rate |
|---|---|---|---:|---:|---:|---:|
| Enterprise Steady | Steady | `token_bucket` | 720 | 720 | 0 | 0.0% |
| Pro Bursty | Bursty | `token_bucket` | 300 | 95 | 205 | 68.33% |
| Abusive Flood | Sustained Attack | `sliding_window` (limit=20) | 800 | 20 | 780 | **97.5%** |

### 3. Latency Overhead (Limiter ON vs OFF)

| Metric | Limiter OFF | Limiter ON | Measured Overhead |
|---|---:|---:|---:|
| **Sequential HTTP p50** | 2.370 ms | 4.332 ms | **+1.962 ms** |
| **Sequential HTTP p95** | 2.999 ms | 5.603 ms | **+2.604 ms** |
| **Sequential HTTP p99** | 3.120 ms | 5.939 ms | **+2.819 ms** |
| **Middleware Internal (`X-RateLimit-Overhead-Ms`)** | — | — | **avg 2.287 ms / p95 1.001 ms** |

> Reproduce these benchmarks anytime:
> ```bash
> python loadtest/benchmark.py
> # Or against Docker Compose stack:
> python loadtest/benchmark.py --base-url http://localhost:8000
> ```

---

## Project Structure

```text
distributed-rate-limiter/
├── backend/
│   ├── alembic/                  # PostgreSQL / SQLite schema migrations
│   ├── app/
│   │   ├── api/v1/               # Tenants, Rules, Metrics, Alerts, Gateway & Health APIs
│   │   ├── lua/                  # token_bucket.lua & sliding_window.lua
│   │   ├── middleware/           # Pure-ASGI RateLimitMiddleware
│   │   ├── models/               # SQLAlchemy ORM models
│   │   ├── schemas/              # Pydantic v2 request/response schemas
│   │   └── services/             # Lua engine, L1/L2 rule cache, metrics hub, batched breach logger
│   ├── tests/                    # Pytest unit, concurrency (200 coroutines), & integration tests
│   └── Dockerfile
├── frontend/                     # React + Vite + Tailwind + Recharts live dashboard
├── loadtest/
│   ├── generator.py              # Asyncio + httpx multi-tenant load generator
│   ├── benchmark.py              # Limiter ON vs OFF latency & throughput benchmark
│   └── generate_demo_gif.py      # Generates docs/demo.gif from live server telemetry
├── .github/workflows/ci.yml      # GitHub Actions (Postgres + Redis service tests + Vite build)
└── docker-compose.yml            # Full stack: Postgres, Redis, FastAPI, React/Nginx
```

---

## Setup & Running

### Option A: Full Stack with Docker Compose (Recommended)

```bash
docker compose up -d --build
```

- **React Dashboard**: http://localhost:3000
- **FastAPI Swagger Docs**: http://localhost:8000/docs
- **Prometheus Metrics**: http://localhost:8000/metrics

### Option B: Local Development (No Docker Required)

1. **Start Backend** (uses SQLite WAL + in-process FakeRedis with Lua support):
   ```bash
   cd backend
   pip install -r requirements.txt
   alembic upgrade head
   USE_FAKE_REDIS=true uvicorn app.main:app --reload --port 8000
   ```
   *(On Windows PowerShell: `$env:USE_FAKE_REDIS="true"; python -m uvicorn app.main:app --reload --port 8000`)*

2. **Start Frontend Dashboard**:
   ```bash
   cd frontend
   npm install
   npm run dev
   ```
   Open http://localhost:5173.

3. **Run Tests**:
   ```bash
   cd backend
   pytest -v
   ```

4. **Run Load Generator**:
   ```bash
   python loadtest/generator.py --base-url http://localhost:8000 --pattern mixed --scale 2
   ```

---

## Response Headers

Every request passing through `/api/v1/gateway/*` receives standardized rate-limit metadata headers:

- `X-RateLimit-Limit`: Effective quota or burst capacity for the matched rule
- `X-RateLimit-Remaining`: Remaining tokens/requests in the current bucket/window
- `X-RateLimit-Reset`: Unix epoch timestamp when quota resets/refills
- `X-RateLimit-Algorithm`: `token_bucket` or `sliding_window`
- `X-RateLimit-Overhead-Ms`: Server-side limiter decision duration in milliseconds
- `X-RateLimit-Status`: `enforced`, `degraded-fail-open`, or `degraded-fail-closed`
- `Retry-After`: Seconds until the next request can succeed (included on `HTTP 429`)
