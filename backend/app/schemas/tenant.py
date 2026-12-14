from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class TenantBase(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    tier: Literal["free", "pro", "enterprise", "internal"] = "free"
    is_active: bool = True


class TenantCreate(TenantBase):
    api_key: str | None = Field(default=None, min_length=8, max_length=128)


class TenantUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    tier: Literal["free", "pro", "enterprise", "internal"] | None = None
    is_active: bool | None = None


class RuleSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    endpoint_pattern: str
    algorithm: str
    limit: int
    window_seconds: int
    burst_capacity: int
    refill_rate: float
    failure_mode: str
    is_enabled: bool


class TenantOut(TenantBase):
    model_config = ConfigDict(from_attributes=True)

    id: str
    api_key: str
    created_at: datetime
    updated_at: datetime
    rules: list[RuleSummary] = Field(default_factory=list)
