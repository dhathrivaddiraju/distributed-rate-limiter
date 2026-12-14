"""Initial schema for tenants, rate_limit_rules, breach_events, alert_rules, alert_events.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-14
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial_schema"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "tenants",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("api_key", sa.String(length=128), nullable=False),
        sa.Column("tier", sa.String(length=32), nullable=False, server_default="free"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_tenants_name", "tenants", ["name"], unique=True)
    op.create_index("ix_tenants_api_key", "tenants", ["api_key"], unique=True)

    op.create_table(
        "rate_limit_rules",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("endpoint_pattern", sa.String(length=255), nullable=False, server_default="*"),
        sa.Column("algorithm", sa.String(length=32), nullable=False, server_default="token_bucket"),
        sa.Column("limit", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("window_seconds", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("burst_capacity", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("refill_rate", sa.Float(), nullable=False, server_default="1.6667"),
        sa.Column("failure_mode", sa.String(length=16), nullable=False, server_default="fail_open"),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_rate_limit_rules_tenant_id", "rate_limit_rules", ["tenant_id"], unique=False)
    op.create_index(
        "ix_rules_tenant_endpoint",
        "rate_limit_rules",
        ["tenant_id", "endpoint_pattern"],
        unique=True,
    )

    op.create_table(
        "breach_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("rule_id", sa.String(length=36), nullable=True),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("endpoint", sa.String(length=255), nullable=False),
        sa.Column("method", sa.String(length=16), nullable=False, server_default="GET"),
        sa.Column("algorithm", sa.String(length=32), nullable=False),
        sa.Column("reason", sa.String(length=255), nullable=False),
        sa.Column("client_ip", sa.String(length=64), nullable=True),
        sa.Column("retry_after", sa.Float(), nullable=False, server_default="1.0"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_breach_tenant_ts", "breach_events", ["tenant_id", "timestamp"], unique=False)
    op.create_index("ix_breach_timestamp", "breach_events", ["timestamp"], unique=False)

    op.create_table(
        "alert_rules",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=True),
        sa.Column("block_threshold", sa.Integer(), nullable=False, server_default="20"),
        sa.Column("window_minutes", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("webhook_url", sa.String(length=500), nullable=True),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_alert_rules_tenant_id", "alert_rules", ["tenant_id"], unique=False)

    op.create_table(
        "alert_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("alert_rule_id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("tenant_name", sa.String(length=120), nullable=False),
        sa.Column("blocks_observed", sa.Integer(), nullable=False),
        sa.Column("threshold", sa.Integer(), nullable=False),
        sa.Column("window_minutes", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="active"),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("webhook_delivered", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("triggered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["alert_rule_id"], ["alert_rules.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_alert_events_tenant_id", "alert_events", ["tenant_id"], unique=False)
    op.create_index("ix_alert_events_status_ts", "alert_events", ["status", "triggered_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_alert_events_status_ts", table_name="alert_events")
    op.drop_index("ix_alert_events_tenant_id", table_name="alert_events")
    op.drop_table("alert_events")
    op.drop_index("ix_alert_rules_tenant_id", table_name="alert_rules")
    op.drop_table("alert_rules")
    op.drop_index("ix_breach_timestamp", table_name="breach_events")
    op.drop_index("ix_breach_tenant_ts", table_name="breach_events")
    op.drop_table("breach_events")
    op.drop_index("ix_rules_tenant_endpoint", table_name="rate_limit_rules")
    op.drop_index("ix_rate_limit_rules_tenant_id", table_name="rate_limit_rules")
    op.drop_table("rate_limit_rules")
    op.drop_index("ix_tenants_api_key", table_name="tenants")
    op.drop_index("ix_tenants_name", table_name="tenants")
    op.drop_table("tenants")
