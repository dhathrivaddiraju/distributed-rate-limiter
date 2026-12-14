from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class RateLimitRule(Base):
    """Per-tenant rate limit configuration supporting Token Bucket & Sliding Window."""

    __tablename__ = "rate_limit_rules"
    __table_args__ = (
        Index("ix_rules_tenant_endpoint", "tenant_id", "endpoint_pattern", unique=True),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    endpoint_pattern: Mapped[str] = mapped_column(String(255), nullable=False, default="*")
    algorithm: Mapped[str] = mapped_column(String(32), nullable=False, default="token_bucket")
    limit: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    window_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    burst_capacity: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    refill_rate: Mapped[float] = mapped_column(Float, nullable=False, default=1.6667)
    failure_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="fail_open")
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    tenant = relationship("Tenant", back_populates="rules")
