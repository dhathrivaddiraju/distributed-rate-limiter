from __future__ import annotations

from datetime import datetime
from pydantic import BaseModel, ConfigDict


class OverviewMetrics(BaseModel):
    total_requests: int
    allowed_requests: int
    blocked_requests: int
    block_rate_pct: float
    active_tenants: int
    active_alerts: int
    avg_overhead_ms: float
    p95_overhead_ms: float
    redis_status: str
    limiter_enabled: bool
    default_failure_mode: str


class TimeSeriesPoint(BaseModel):
    bucket: str
    allowed: int
    blocked: int
    total: int


class TenantMetricsRow(BaseModel):
    tenant_id: str
    tenant_name: str
    tier: str
    allowed: int
    blocked: int
    total: int
    block_rate_pct: float
    primary_algorithm: str


class TopOffenderRow(BaseModel):
    tenant_id: str
    tenant_name: str
    tier: str
    blocked_requests: int
    total_requests: int
    block_rate_pct: float
    last_breach_at: datetime | None = None


class BreachEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    tenant_id: str
    tenant_name: str | None = None
    rule_id: str | None = None
    timestamp: datetime
    endpoint: str
    method: str
    algorithm: str
    reason: str
    client_ip: str | None = None
    retry_after: float
