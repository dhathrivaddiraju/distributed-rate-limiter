from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def generate_api_key(prefix: str = "gk_live") -> str:
    """Generate a high-entropy tenant API key."""
    return f"{prefix}_{secrets.token_urlsafe(24)}"


class Tenant(Base):
    """API consumer / customer account with its own rate-limit rules."""

    __tablename__ = "tenants"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True, index=True)
    api_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    tier: Mapped[str] = mapped_column(String(32), nullable=False, default="free")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    rules = relationship(
        "RateLimitRule",
        back_populates="tenant",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    breach_events = relationship(
        "BreachEvent",
        back_populates="tenant",
        cascade="all, delete-orphan",
    )
    alert_rules = relationship(
        "AlertRule",
        back_populates="tenant",
        cascade="all, delete-orphan",
    )
    alert_events = relationship(
        "AlertEvent",
        back_populates="tenant",
        cascade="all, delete-orphan",
    )
