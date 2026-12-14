from __future__ import annotations

import logging
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import settings
from app.models.alert import AlertRule
from app.models.rule import RateLimitRule
from app.models.tenant import Tenant

logger = logging.getLogger(__name__)

DEMO_TENANTS = [
    {
        "name": "Acme Free Tier",
        "api_key": "gk_demo_free_100rpm",
        "tier": "free",
        "rules": [
            {
                "endpoint_pattern": "*",
                "algorithm": "token_bucket",
                "limit": 30,
                "window_seconds": 60,
                "burst_capacity": 15,
                "refill_rate": 0.5,
                "failure_mode": "fail_open",
            }
        ],
    },
    {
        "name": "Nimbus Pro SaaS",
        "api_key": "gk_demo_pro_1000rpm",
        "tier": "pro",
        "rules": [
            {
                "endpoint_pattern": "/api/v1/gateway/infer",
                "algorithm": "sliding_window",
                "limit": 40,
                "window_seconds": 10,
                "burst_capacity": 40,
                "refill_rate": 4.0,
                "failure_mode": "fail_closed",
            },
            {
                "endpoint_pattern": "*",
                "algorithm": "token_bucket",
                "limit": 300,
                "window_seconds": 60,
                "burst_capacity": 80,
                "refill_rate": 5.0,
                "failure_mode": "fail_open",
            },
        ],
    },
    {
        "name": "Vertex Enterprise AI",
        "api_key": "gk_demo_ent_10krpm",
        "tier": "enterprise",
        "rules": [
            {
                "endpoint_pattern": "*",
                "algorithm": "token_bucket",
                "limit": 5000,
                "window_seconds": 60,
                "burst_capacity": 500,
                "refill_rate": 83.333,
                "failure_mode": "fail_open",
            }
        ],
    },
    {
        "name": "Rogue Scraper Bot",
        "api_key": "gk_demo_abuse_strict",
        "tier": "free",
        "rules": [
            {
                "endpoint_pattern": "*",
                "algorithm": "sliding_window",
                "limit": 8,
                "window_seconds": 10,
                "burst_capacity": 8,
                "refill_rate": 0.8,
                "failure_mode": "fail_closed",
            }
        ],
    },
]


async def seed_demo_data(session_factory: async_sessionmaker[AsyncSession]) -> None:
    """Idempotently seed demo tenants, rules, and a default global breach alert rule."""
    async with session_factory() as session:
        existing_count = len((await session.execute(select(Tenant.id))).scalars().all())
        if existing_count == 0:
            for item in DEMO_TENANTS:
                tenant = Tenant(
                    name=item["name"],
                    api_key=item["api_key"],
                    tier=item["tier"],
                    is_active=True,
                )
                session.add(tenant)
                await session.flush()

                for r in item["rules"]:
                    session.add(
                        RateLimitRule(
                            tenant_id=tenant.id,
                            endpoint_pattern=r["endpoint_pattern"],
                            algorithm=r["algorithm"],
                            limit=r["limit"],
                            window_seconds=r["window_seconds"],
                            burst_capacity=r["burst_capacity"],
                            refill_rate=r["refill_rate"],
                            failure_mode=r["failure_mode"],
                            is_enabled=True,
                        )
                    )
            logger.info("Seeded %d demo tenants and rate-limit rules.", len(DEMO_TENANTS))

        alert_rules = (await session.execute(select(AlertRule.id))).scalars().all()
        if not alert_rules:
            session.add(
                AlertRule(
                    name="Global Abuse Spike Alert",
                    tenant_id=None,
                    block_threshold=settings.DEFAULT_ALERT_THRESHOLD_BLOCKS,
                    window_minutes=settings.DEFAULT_ALERT_WINDOW_MINUTES,
                    webhook_url=None,
                    is_enabled=True,
                )
            )
            logger.info("Seeded default global breach alert rule.")

        await session.commit()
