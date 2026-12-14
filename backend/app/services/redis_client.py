from __future__ import annotations

import logging
import time
from typing import Any

import redis.asyncio as aioredis

from app.config import settings

logger = logging.getLogger(__name__)


class RedisCircuitBreaker:
    """
    Lightweight circuit breaker protecting API request latency during Redis outages.
    When consecutive Redis errors reach `threshold`, the breaker opens for `cooldown_sec`
    so requests fail-open or fail-closed in <1ms instead of blocking on socket timeouts.
    """

    def __init__(self, threshold: int = 3, cooldown_sec: float = 10.0) -> None:
        self.threshold = threshold
        self.cooldown_sec = cooldown_sec
        self.consecutive_failures = 0
        self.opened_at: float | None = None

    @property
    def is_open(self) -> bool:
        if self.opened_at is None:
            return False
        if (time.monotonic() - self.opened_at) >= self.cooldown_sec:
            # Half-open: allow one probe attempt
            return False
        return True

    def record_success(self) -> None:
        self.consecutive_failures = 0
        self.opened_at = None

    def record_failure(self) -> None:
        self.consecutive_failures += 1
        if self.consecutive_failures >= self.threshold and self.opened_at is None:
            self.opened_at = time.monotonic()
            logger.warning(
                "Redis circuit breaker OPENED after %d failures (cooldown=%.1fs)",
                self.consecutive_failures,
                self.cooldown_sec,
            )

    @property
    def status(self) -> str:
        if self.opened_at is not None and self.is_open:
            return "degraded_open"
        if self.consecutive_failures > 0:
            return "degraded_half_open"
        return "healthy"


async def create_redis_client() -> Any:
    """Create either an async Redis connection pool or an in-process FakeRedis(Lua) client."""
    if settings.USE_FAKE_REDIS:
        import fakeredis.aioredis

        logger.info("Initializing in-process FakeRedis (Lua enabled) for dev/testing")
        return fakeredis.aioredis.FakeRedis(decode_responses=True)

    client = aioredis.from_url(
        settings.REDIS_URL,
        decode_responses=True,
        socket_timeout=settings.REDIS_SOCKET_TIMEOUT,
        socket_connect_timeout=settings.REDIS_CONNECT_TIMEOUT,
        retry_on_timeout=False,
        health_check_interval=15,
    )
    return client
