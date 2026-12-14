from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class AlertRule(Base):
    """Breach threshold rule: triggers an alert when a tenant exceeds N blocks in M minutes."""

    __tablename__ = "alert_rules"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    tenant_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=True, index=True
    )
    block_threshold: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    window_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    webhook_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    tenant = relationship("Tenant", back_populates="alert_rules")
    alert_events = relationship(
        "AlertEvent", back_populates="alert_rule", cascade="all, delete-orphan"
    )


class AlertEvent(Base):
    """Triggered breach alert persisted for dashboard banners & webhook delivery audit."""

    __tablename__ = "alert_events"
    __table_args__ = (
        Index("ix_alert_events_status_ts", "status", "triggered_at"),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    alert_rule_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("alert_rules.id", ondelete="CASCADE"), nullable=False
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tenant_name: Mapped[str] = mapped_column(String(120), nullable=False)
    blocks_observed: Mapped[int] = mapped_column(Integer, nullable=False)
    threshold: Mapped[int] = mapped_column(Integer, nullable=False)
    window_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    message: Mapped[str] = mapped_column(Text, nullable=False)
    webhook_delivered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    triggered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    alert_rule = relationship("AlertRule", back_populates="alert_events")
    tenant = relationship("Tenant", back_populates="alert_events")
