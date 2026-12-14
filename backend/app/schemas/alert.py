from __future__ import annotations

from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class AlertRuleCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    tenant_id: str | None = None
    block_threshold: int = Field(default=20, ge=1, le=1_000_000)
    window_minutes: int = Field(default=5, ge=1, le=1440)
    webhook_url: str | None = Field(default=None, max_length=500)
    is_enabled: bool = True


class AlertRuleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    block_threshold: int | None = Field(default=None, ge=1, le=1_000_000)
    window_minutes: int | None = Field(default=None, ge=1, le=1440)
    webhook_url: str | None = Field(default=None, max_length=500)
    is_enabled: bool | None = None


class AlertRuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    tenant_id: str | None
    block_threshold: int
    window_minutes: int
    webhook_url: str | None
    is_enabled: bool
    created_at: datetime


class AlertEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    alert_rule_id: str
    tenant_id: str
    tenant_name: str
    blocks_observed: int
    threshold: int
    window_minutes: int
    status: str
    message: str
    webhook_delivered: bool
    triggered_at: datetime
    acknowledged_at: datetime | None = None
