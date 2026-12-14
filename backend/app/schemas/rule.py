from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class RateLimitRuleBase(BaseModel):
    endpoint_pattern: str = Field(default="*", min_length=1, max_length=255)
    algorithm: Literal["token_bucket", "sliding_window"] = "token_bucket"
    limit: int = Field(default=100, ge=1, le=10_000_000)
    window_seconds: int = Field(default=60, ge=1, le=86400)
    burst_capacity: int | None = Field(default=None, ge=1, le=10_000_000)
    refill_rate: float | None = Field(default=None, gt=0, le=1_000_000)
    failure_mode: Literal["fail_open", "fail_closed"] = "fail_open"
    is_enabled: bool = True


class RateLimitRuleCreate(RateLimitRuleBase):
    tenant_id: str

    @model_validator(mode="after")
    def populate_defaults(self) -> "RateLimitRuleCreate":
        if self.burst_capacity is None:
            self.burst_capacity = self.limit
        if self.refill_rate is None:
            self.refill_rate = round(self.limit / self.window_seconds, 6)
        return self


class RateLimitRuleUpdate(BaseModel):
    endpoint_pattern: str | None = Field(default=None, min_length=1, max_length=255)
    algorithm: Literal["token_bucket", "sliding_window"] | None = None
    limit: int | None = Field(default=None, ge=1, le=10_000_000)
    window_seconds: int | None = Field(default=None, ge=1, le=86400)
    burst_capacity: int | None = Field(default=None, ge=1, le=10_000_000)
    refill_rate: float | None = Field(default=None, gt=0, le=1_000_000)
    failure_mode: Literal["fail_open", "fail_closed"] | None = None
    is_enabled: bool | None = None


class RateLimitRuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    tenant_id: str
    endpoint_pattern: str
    algorithm: str
    limit: int
    window_seconds: int
    burst_capacity: int
    refill_rate: float
    failure_mode: str
    is_enabled: bool
    created_at: datetime
    updated_at: datetime
