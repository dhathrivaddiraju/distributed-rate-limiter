from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict, dataclass
from typing import Any

from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.config import settings
from app.models.tenant import Tenant

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class CachedRule:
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


@dataclass(slots=True)
class CachedTenantConfig:
    tenant_id: str
    tenant_name: str
    tier: str
    api_key: str
    is_active: bool
    rules: list[CachedRule]


class RuleCacheService:
    """
    Two-tier rule lookup cache (L1 in-memory TTL + L2 Redis JSON)
    so FastAPI middleware never queries Postgres on the hot request path.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        redis_client: Any,
        l1_ttl_sec: int = settings.RULE_CACHE_L1_TTL_SEC,
        l2_ttl_sec: int = settings.RULE_CACHE_L2_TTL_SEC,
    ) -> None:
        self.session_factory = session_factory
        self.redis = redis_client
        self.l1_ttl_sec = l1_ttl_sec
        self.l2_ttl_sec = l2_ttl_sec
        self._l1: dict[str, tuple[float, CachedTenantConfig | None]] = {}

    @staticmethod
    def _redis_key(api_key: str) -> str:
        return f"rulecache:apikey:{api_key}"

    @staticmethod
    def _serialize(cfg: CachedTenantConfig) -> str:
        return json.dumps(
            {
                "tenant_id": cfg.tenant_id,
                "tenant_name": cfg.tenant_name,
                "tier": cfg.tier,
                "api_key": cfg.api_key,
                "is_active": cfg.is_active,
                "rules": [asdict(r) for r in cfg.rules],
            }
        )

    @staticmethod
    def _deserialize(raw: str) -> CachedTenantConfig:
        data = json.loads(raw)
        return CachedTenantConfig(
            tenant_id=data["tenant_id"],
            tenant_name=data["tenant_name"],
            tier=data["tier"],
            api_key=data["api_key"],
            is_active=data["is_active"],
            rules=[CachedRule(**r) for r in data.get("rules", [])],
        )

    async def get_tenant_by_api_key(self, api_key: str) -> CachedTenantConfig | None:
        now = time.monotonic()

        # L1 check
        entry = self._l1.get(api_key)
        if entry is not None:
            expires_at, cached_val = entry
            if now < expires_at:
                return cached_val
            self._l1.pop(api_key, None)

        # L2 Redis check
        if self.redis is not None:
            try:
                raw = await self.redis.get(self._redis_key(api_key))
                if raw is not None:
                    if raw == "__MISSING__":
                        self._l1[api_key] = (now + min(5, self.l1_ttl_sec), None)
                        return None
                    cfg = self._deserialize(raw)
                    self._l1[api_key] = (now + self.l1_ttl_sec, cfg)
                    return cfg
            except RedisError as exc:
                logger.debug("Redis L2 rule cache miss/error: %s", exc)

        # Authoritative DB lookup
        async with self.session_factory() as session:
            stmt = (
                select(Tenant)
                .options(selectinload(Tenant.rules))
                .where(Tenant.api_key == api_key)
            )
            result = await session.execute(stmt)
            tenant = result.scalar_one_or_none()

        if tenant is None:
            self._l1[api_key] = (now + min(5, self.l1_ttl_sec), None)
            if self.redis is not None:
                try:
                    await self.redis.set(self._redis_key(api_key), "__MISSING__", ex=15)
                except RedisError:
                    pass
            return None

        cfg = CachedTenantConfig(
            tenant_id=tenant.id,
            tenant_name=tenant.name,
            tier=tenant.tier,
            api_key=tenant.api_key,
            is_active=tenant.is_active,
            rules=[
                CachedRule(
                    id=r.id,
                    tenant_id=r.tenant_id,
                    endpoint_pattern=r.endpoint_pattern,
                    algorithm=r.algorithm,
                    limit=r.limit,
                    window_seconds=r.window_seconds,
                    burst_capacity=r.burst_capacity,
                    refill_rate=r.refill_rate,
                    failure_mode=r.failure_mode,
                    is_enabled=r.is_enabled,
                )
                for r in tenant.rules
            ],
        )

        self._l1[api_key] = (now + self.l1_ttl_sec, cfg)
        if self.redis is not None:
            try:
                await self.redis.set(
                    self._redis_key(api_key),
                    self._serialize(cfg),
                    ex=self.l2_ttl_sec,
                )
            except RedisError:
                pass
        return cfg

    @staticmethod
    def match_rule(rules: list[CachedRule], path: str) -> CachedRule | None:
        """
        Match the most specific enabled rule for a request path:
        1. Exact endpoint match (e.g. /api/v1/gateway/infer)
        2. Longest prefix wildcard match (e.g. /api/v1/gateway/*)
        3. Global wildcard (*)
        """
        enabled = [r for r in rules if r.is_enabled]
        if not enabled:
            return None

        exact = [r for r in enabled if r.endpoint_pattern == path]
        if exact:
            return exact[0]

        prefix_matches: list[tuple[int, CachedRule]] = []
        for rule in enabled:
            pat = rule.endpoint_pattern
            if pat != "*" and pat.endswith("*"):
                prefix = pat[:-1]
                if path.startswith(prefix):
                    prefix_matches.append((len(prefix), rule))
        if prefix_matches:
            prefix_matches.sort(key=lambda item: item[0], reverse=True)
            return prefix_matches[0][1]

        wildcards = [r for r in enabled if r.endpoint_pattern == "*"]
        return wildcards[0] if wildcards else None

    async def invalidate_api_key(self, api_key: str) -> None:
        self._l1.pop(api_key, None)
        if self.redis is not None:
            try:
                await self.redis.delete(self._redis_key(api_key))
            except RedisError:
                pass

    async def invalidate_all(self) -> None:
        self._l1.clear()
        if self.redis is not None:
            try:
                keys = []
                async for k in self.redis.scan_iter(match="rulecache:apikey:*", count=200):
                    keys.append(k)
                if keys:
                    await self.redis.delete(*keys)
            except RedisError:
                pass
