from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.database import get_db
from app.models.alert import AlertEvent
from app.models.breach import BreachEvent
from app.models.tenant import Tenant
from app.schemas.metrics import (
    BreachEventOut,
    OverviewMetrics,
    TenantMetricsRow,
    TimeSeriesPoint,
    TopOffenderRow,
)

router = APIRouter()


class LimiterTogglePayload(BaseModel):
    enabled: bool


class SimulateTrafficPayload(BaseModel):
    api_key: str
    count: int = 30
    endpoint: str = "/api/v1/gateway/ping"


async def _build_overview(request: Request, db: AsyncSession) -> OverviewMetrics:
    store = request.app.state.metrics_store
    allowed, blocked = await store.get_totals()
    total = allowed + blocked
    block_rate = round((blocked / total) * 100.0, 2) if total > 0 else 0.0
    avg_ms, p95_ms = store.get_latency_stats()

    active_tenants = int(
        (await db.execute(select(func.count(Tenant.id)).where(Tenant.is_active.is_(True)))).scalar_one()
        or 0
    )
    active_alerts = int(
        (
            await db.execute(select(func.count(AlertEvent.id)).where(AlertEvent.status == "active"))
        ).scalar_one()
        or 0
    )

    return OverviewMetrics(
        total_requests=total,
        allowed_requests=allowed,
        blocked_requests=blocked,
        block_rate_pct=block_rate,
        active_tenants=active_tenants,
        active_alerts=active_alerts,
        avg_overhead_ms=avg_ms,
        p95_overhead_ms=p95_ms,
        redis_status=request.app.state.rate_limiter.breaker.status,
        limiter_enabled=getattr(request.app.state, "limiter_enabled", settings.RATE_LIMITER_ENABLED),
        default_failure_mode=settings.DEFAULT_FAILURE_MODE,
    )


@router.get("/overview", response_model=OverviewMetrics)
async def get_overview(request: Request, db: AsyncSession = Depends(get_db)) -> OverviewMetrics:
    return await _build_overview(request, db)


@router.get("/timeseries", response_model=list[TimeSeriesPoint])
async def get_timeseries(
    request: Request,
    points: int = Query(default=24, ge=6, le=120),
) -> list[TimeSeriesPoint]:
    raw = await request.app.state.metrics_store.get_timeseries(points=points)
    return [TimeSeriesPoint(**item) for item in raw]


@router.get("/tenants", response_model=list[TenantMetricsRow])
async def get_tenant_metrics(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> list[TenantMetricsRow]:
    tenants = list(
        (await db.execute(select(Tenant).options(selectinload(Tenant.rules)))).scalars().all()
    )
    store = request.app.state.metrics_store
    rows: list[TenantMetricsRow] = []
    for t in tenants:
        allowed, blocked = await store.get_tenant_counts(t.id)
        total = allowed + blocked
        block_rate = round((blocked / total) * 100.0, 2) if total > 0 else 0.0
        primary_algo = t.rules[0].algorithm if t.rules else "none"
        rows.append(
            TenantMetricsRow(
                tenant_id=t.id,
                tenant_name=t.name,
                tier=t.tier,
                allowed=allowed,
                blocked=blocked,
                total=total,
                block_rate_pct=block_rate,
                primary_algorithm=primary_algo,
            )
        )
    rows.sort(key=lambda r: r.total, reverse=True)
    return rows


@router.get("/top-offenders", response_model=list[TopOffenderRow])
async def get_top_offenders(
    request: Request,
    limit: int = Query(default=10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
) -> list[TopOffenderRow]:
    tenants = list((await db.execute(select(Tenant))).scalars().all())
    store = request.app.state.metrics_store

    # Fetch last breach timestamp per tenant from durable breach log
    last_breaches_res = await db.execute(
        select(BreachEvent.tenant_id, func.max(BreachEvent.timestamp)).group_by(BreachEvent.tenant_id)
    )
    last_breach_map = {row[0]: row[1] for row in last_breaches_res.all()}

    breach_counts_res = await db.execute(
        select(BreachEvent.tenant_id, func.count(BreachEvent.id)).group_by(BreachEvent.tenant_id)
    )
    db_breach_map = {row[0]: int(row[1]) for row in breach_counts_res.all()}

    rows: list[TopOffenderRow] = []
    for t in tenants:
        allowed, redis_blocked = await store.get_tenant_counts(t.id)
        blocked = max(redis_blocked, db_breach_map.get(t.id, 0))
        total = allowed + blocked
        if blocked == 0:
            continue
        rows.append(
            TopOffenderRow(
                tenant_id=t.id,
                tenant_name=t.name,
                tier=t.tier,
                blocked_requests=blocked,
                total_requests=total,
                block_rate_pct=round((blocked / total) * 100.0, 2) if total > 0 else 0.0,
                last_breach_at=last_breach_map.get(t.id),
            )
        )
    rows.sort(key=lambda r: r.blocked_requests, reverse=True)
    return rows[:limit]


@router.get("/breaches", response_model=list[BreachEventOut])
async def get_recent_breaches(
    tenant_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> list[BreachEventOut]:
    stmt = (
        select(BreachEvent, Tenant.name)
        .join(Tenant, Tenant.id == BreachEvent.tenant_id)
        .order_by(BreachEvent.timestamp.desc())
        .limit(limit)
    )
    if tenant_id:
        stmt = stmt.where(BreachEvent.tenant_id == tenant_id)
    rows = (await db.execute(stmt)).all()
    return [
        BreachEventOut(
            id=b.id,
            tenant_id=b.tenant_id,
            tenant_name=t_name,
            rule_id=b.rule_id,
            timestamp=b.timestamp,
            endpoint=b.endpoint,
            method=b.method,
            algorithm=b.algorithm,
            reason=b.reason,
            client_ip=b.client_ip,
            retry_after=b.retry_after,
        )
        for b, t_name in rows
    ]


@router.post("/limiter-toggle")
async def toggle_limiter(payload: LimiterTogglePayload, request: Request) -> dict:
    request.app.state.limiter_enabled = payload.enabled
    return {"limiter_enabled": request.app.state.limiter_enabled}


@router.post("/reset")
async def reset_metrics(request: Request) -> dict:
    await request.app.state.metrics_store.reset()
    return {"status": "reset"}


@router.post("/simulate")
async def simulate_traffic(payload: SimulateTrafficPayload, request: Request) -> dict:
    """Send real HTTP requests through the ASGI rate-limiting middleware for live demos."""
    from httpx import ASGITransport, AsyncClient

    count = max(1, min(payload.count, 200))
    allowed = 0
    blocked = 0
    errors = 0
    transport = ASGITransport(app=request.app)
    async with AsyncClient(transport=transport, base_url="http://gatekeeper-sim") as client:
        async def _hit() -> int:
            r = await client.get(payload.endpoint, headers={"X-API-Key": payload.api_key})
            return r.status_code

        codes = await asyncio.gather(*[_hit() for _ in range(count)])

    for code in codes:
        if code == 200:
            allowed += 1
        elif code == 429:
            blocked += 1
        else:
            errors += 1

    await request.app.state.breach_logger.flush_pending()
    return {
        "sent": count,
        "allowed": allowed,
        "blocked": blocked,
        "errors": errors,
        "endpoint": payload.endpoint,
    }


@router.get("/stream")
async def stream_metrics(request: Request) -> StreamingResponse:
    """Server-Sent Events (SSE) stream pushing live telemetry updates every second."""
    store = request.app.state.metrics_store
    queue = store.subscribe()

    async def event_generator():
        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=1.0)
                    yield f"data: {msg}\n\n"
                except asyncio.TimeoutError:
                    allowed, blocked = await store.get_totals()
                    avg_ms, p95_ms = store.get_latency_stats()
                    snapshot = {
                        "type": "tick",
                        "data": {
                            "allowed": allowed,
                            "blocked": blocked,
                            "total": allowed + blocked,
                            "avg_overhead_ms": avg_ms,
                            "p95_overhead_ms": p95_ms,
                            "timeseries": await store.get_timeseries(points=24),
                        },
                    }
                    yield f"data: {json.dumps(snapshot)}\n\n"
        finally:
            store.unsubscribe(queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
