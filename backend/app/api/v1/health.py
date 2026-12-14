from __future__ import annotations

from fastapi import APIRouter, Request, Response
from sqlalchemy import text

from app.config import settings
from app.database import AsyncSessionLocal

router = APIRouter(tags=["Health & Observability"])


@router.get("/health")
async def health() -> dict:
    return {"status": "ok", "service": settings.APP_NAME, "version": settings.APP_VERSION}


@router.get("/ready")
async def ready(request: Request) -> dict:
    db_ok = False
    redis_ok = False
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
            db_ok = True
    except Exception:
        db_ok = False

    redis_client = getattr(request.app.state, "redis", None)
    if redis_client is not None:
        try:
            await redis_client.ping()
            redis_ok = True
        except Exception:
            redis_ok = False

    breaker = request.app.state.rate_limiter.breaker
    return {
        "status": "ready" if db_ok else "degraded",
        "database": "connected" if db_ok else "disconnected",
        "redis": "connected" if redis_ok else "disconnected",
        "circuit_breaker": breaker.status,
        "default_failure_mode": settings.DEFAULT_FAILURE_MODE,
    }


@router.get("/metrics")
async def prometheus_metrics(request: Request) -> Response:
    store = request.app.state.metrics_store
    allowed, blocked = await store.get_totals()
    avg_ms, p95_ms = store.get_latency_stats()
    breaker_open = 1 if request.app.state.rate_limiter.breaker.is_open else 0

    lines = [
        "# HELP gatekeeper_requests_total Total API requests evaluated by the rate limiter.",
        "# TYPE gatekeeper_requests_total counter",
        f'gatekeeper_requests_total{{decision="allowed"}} {allowed}',
        f'gatekeeper_requests_total{{decision="blocked"}} {blocked}',
        "# HELP gatekeeper_limiter_overhead_ms Rate-limiter evaluation overhead in milliseconds.",
        "# TYPE gatekeeper_limiter_overhead_ms gauge",
        f'gatekeeper_limiter_overhead_ms{{stat="avg"}} {avg_ms}',
        f'gatekeeper_limiter_overhead_ms{{stat="p95"}} {p95_ms}',
        "# HELP gatekeeper_redis_circuit_open Whether Redis circuit breaker is open (1=open, 0=closed).",
        "# TYPE gatekeeper_redis_circuit_open gauge",
        f"gatekeeper_redis_circuit_open {breaker_open}",
    ]
    return Response(content="\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")
