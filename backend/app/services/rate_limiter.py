from __future__ import annotations

import logging
import math
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from redis.exceptions import NoScriptError, RedisError

from app.services.redis_client import RedisCircuitBreaker

logger = logging.getLogger(__name__)

LUA_DIR = Path(__file__).resolve().parent.parent / "lua"


@dataclass(slots=True)
class RateLimitDecision:
    allowed: bool
    limit: int
    remaining: int
    retry_after_sec: float
    reset_epoch: int
    algorithm: str
    degraded: bool = False
    status_label: str = "enforced"


class RateLimiterEngine:
    """
    Core distributed rate-limiting engine backed by Redis Lua scripts.
    Preloads scripts on startup via SCRIPT LOAD and executes them atomically via EVALSHA,
    with automatic NOSCRIPT reload recovery and circuit-breaker fault handling.
    """

    def __init__(
        self,
        redis_client: Any,
        circuit_breaker: RedisCircuitBreaker | None = None,
    ) -> None:
        self.redis = redis_client
        self.breaker = circuit_breaker or RedisCircuitBreaker()
        self._scripts: dict[str, str] = {}
        self._shas: dict[str, str] = {}
        self._load_lua_sources()

    def _load_lua_sources(self) -> None:
        self._scripts["token_bucket"] = (LUA_DIR / "token_bucket.lua").read_text(encoding="utf-8")
        self._scripts["sliding_window"] = (LUA_DIR / "sliding_window.lua").read_text(encoding="utf-8")

    async def load_scripts(self) -> None:
        """Load Lua scripts into Redis script cache using SCRIPT LOAD."""
        if self.redis is None:
            return
        try:
            for name, source in self._scripts.items():
                sha = await self.redis.script_load(source)
                self._shas[name] = sha
            self.breaker.record_success()
            logger.info("Preloaded Redis Lua scripts: %s", list(self._shas.keys()))
        except RedisError as exc:
            self.breaker.record_failure()
            logger.warning("Failed to preload Lua scripts into Redis: %s", exc)

    async def _eval_script(self, name: str, keys: list[str], args: list[Any]) -> list[int]:
        sha = self._shas.get(name)
        if not sha:
            sha = await self.redis.script_load(self._scripts[name])
            self._shas[name] = sha

        try:
            res = await self.redis.evalsha(sha, len(keys), *keys, *args)
            return [int(x) for x in res]
        except NoScriptError:
            # Redis restarted or SCRIPT FLUSH occurred — reload atomically and retry once
            sha = await self.redis.script_load(self._scripts[name])
            self._shas[name] = sha
            res = await self.redis.evalsha(sha, len(keys), *keys, *args)
            return [int(x) for x in res]

    @staticmethod
    def build_key(tenant_id: str, endpoint: str, algorithm: str) -> str:
        clean_ep = endpoint.strip() or "*"
        algo_tag = "tb" if algorithm == "token_bucket" else "sw"
        return f"ratelimit:{algo_tag}:{tenant_id}:{clean_ep}"

    async def check_rate_limit(
        self,
        *,
        tenant_id: str,
        endpoint_key: str,
        algorithm: str,
        limit: int,
        window_seconds: int,
        burst_capacity: int,
        refill_rate: float,
        failure_mode: str = "fail_open",
        cost: int = 1,
    ) -> RateLimitDecision:
        now = time.time()

        if self.redis is None or self.breaker.is_open:
            return self._fallback_decision(
                algorithm=algorithm,
                limit=limit,
                window_seconds=window_seconds,
                failure_mode=failure_mode,
                now=now,
            )

        redis_key = self.build_key(tenant_id, endpoint_key, algorithm)

        try:
            if algorithm == "sliding_window":
                window_ms = max(1000, int(window_seconds * 1000))
                nonce = f"{time.monotonic_ns()}:{uuid.uuid4().hex[:12]}"
                raw = await self._eval_script(
                    "sliding_window",
                    [redis_key],
                    [int(limit), window_ms, nonce],
                )
            else:
                idle_ttl = max(60, int(window_seconds * 2))
                raw = await self._eval_script(
                    "token_bucket",
                    [redis_key],
                    [int(burst_capacity), float(refill_rate), int(cost), idle_ttl],
                )

            self.breaker.record_success()
            allowed_flag, remaining, retry_after_ms, reset_after_ms = raw
            retry_after_sec = round(max(0.0, retry_after_ms / 1000.0), 3)
            reset_epoch = int(math.ceil(now + (reset_after_ms / 1000.0)))

            return RateLimitDecision(
                allowed=bool(allowed_flag == 1),
                limit=int(limit if algorithm == "sliding_window" else burst_capacity),
                remaining=int(remaining),
                retry_after_sec=retry_after_sec,
                reset_epoch=reset_epoch,
                algorithm=algorithm,
                degraded=False,
                status_label="enforced",
            )
        except RedisError as exc:
            self.breaker.record_failure()
            logger.error("Redis error during rate limit check (%s): %s", failure_mode, exc)
            return self._fallback_decision(
                algorithm=algorithm,
                limit=limit,
                window_seconds=window_seconds,
                failure_mode=failure_mode,
                now=now,
            )

    @staticmethod
    def _fallback_decision(
        *,
        algorithm: str,
        limit: int,
        window_seconds: int,
        failure_mode: str,
        now: float,
    ) -> RateLimitDecision:
        if failure_mode == "fail_closed":
            return RateLimitDecision(
                allowed=False,
                limit=limit,
                remaining=0,
                retry_after_sec=5.0,
                reset_epoch=int(now + 5),
                algorithm=algorithm,
                degraded=True,
                status_label="degraded-fail-closed",
            )
        return RateLimitDecision(
            allowed=True,
            limit=limit,
            remaining=limit,
            retry_after_sec=0.0,
            reset_epoch=int(now + window_seconds),
            algorithm=algorithm,
            degraded=True,
            status_label="degraded-fail-open",
        )
