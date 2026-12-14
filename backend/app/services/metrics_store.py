from __future__ import annotations

import asyncio
import json
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any

from redis.exceptions import RedisError


class MetricsStore:
    """
    Lightweight real-time metrics store backed by Redis atomic counters + in-memory
    ring buffer for latency percentiles and Server-Sent Events (SSE) broadcasting.
    """

    def __init__(self, redis_client: Any = None) -> None:
        self.redis = redis_client
        self._latencies_ms: deque[float] = deque(maxlen=2000)
        self._mem_allowed = 0
        self._mem_blocked = 0
        self._mem_tenant_allowed: dict[str, int] = {}
        self._mem_tenant_blocked: dict[str, int] = {}
        self._mem_buckets: dict[str, dict[str, int]] = {}
        self._subscribers: set[asyncio.Queue[str]] = set()

    @staticmethod
    def _bucket_key(ts: float | None = None) -> str:
        dt = datetime.fromtimestamp(ts or time.time(), tz=timezone.utc)
        # 5-second buckets for responsive live chart resolution
        sec = (dt.second // 5) * 5
        return dt.replace(second=sec, microsecond=0).strftime("%H:%M:%S")

    async def record_decision(
        self,
        *,
        tenant_id: str,
        allowed: bool,
        overhead_ms: float,
    ) -> None:
        self._latencies_ms.append(overhead_ms)
        bucket = self._bucket_key()

        # In-memory fallback/mirror
        if allowed:
            self._mem_allowed += 1
            self._mem_tenant_allowed[tenant_id] = self._mem_tenant_allowed.get(tenant_id, 0) + 1
        else:
            self._mem_blocked += 1
            self._mem_tenant_blocked[tenant_id] = self._mem_tenant_blocked.get(tenant_id, 0) + 1

        b = self._mem_buckets.setdefault(bucket, {"allowed": 0, "blocked": 0})
        b["allowed" if allowed else "blocked"] += 1
        if len(self._mem_buckets) > 120:
            oldest_key = next(iter(self._mem_buckets))
            if oldest_key != bucket:
                self._mem_buckets.pop(oldest_key, None)

        if self.redis is not None:
            field = "allowed" if allowed else "blocked"
            try:
                pipe = self.redis.pipeline(transaction=False)
                pipe.hincrby("metrics:totals", field, 1)
                pipe.hincrby(f"metrics:tenant:{tenant_id}", field, 1)
                pipe.hincrby(f"metrics:bucket:{bucket}", field, 1)
                pipe.expire(f"metrics:bucket:{bucket}", 900)
                await pipe.execute()
            except RedisError:
                pass

    def get_latency_stats(self) -> tuple[float, float]:
        if not self._latencies_ms:
            return 0.0, 0.0
        samples = sorted(self._latencies_ms)
        avg = sum(samples) / len(samples)
        idx = min(len(samples) - 1, int(0.95 * (len(samples) - 1)))
        return round(avg, 3), round(samples[idx], 3)

    async def get_totals(self) -> tuple[int, int]:
        if self.redis is not None:
            try:
                data = await self.redis.hgetall("metrics:totals")
                if data:
                    return int(data.get("allowed", 0)), int(data.get("blocked", 0))
            except RedisError:
                pass
        return self._mem_allowed, self._mem_blocked

    async def get_tenant_counts(self, tenant_id: str) -> tuple[int, int]:
        if self.redis is not None:
            try:
                data = await self.redis.hgetall(f"metrics:tenant:{tenant_id}")
                if data:
                    return int(data.get("allowed", 0)), int(data.get("blocked", 0))
            except RedisError:
                pass
        return (
            self._mem_tenant_allowed.get(tenant_id, 0),
            self._mem_tenant_blocked.get(tenant_id, 0),
        )

    async def get_timeseries(self, points: int = 24) -> list[dict[str, Any]]:
        now = time.time()
        # Generate chronological 5-second buckets ending at now
        aligned_now = int(now // 5) * 5
        bucket_labels = [
            datetime.fromtimestamp(aligned_now - (i * 5), tz=timezone.utc).strftime("%H:%M:%S")
            for i in range(points - 1, -1, -1)
        ]

        results: list[dict[str, Any]] = []
        if self.redis is not None:
            try:
                pipe = self.redis.pipeline(transaction=False)
                for lbl in bucket_labels:
                    pipe.hgetall(f"metrics:bucket:{lbl}")
                raw_list = await pipe.execute()
                for lbl, raw in zip(bucket_labels, raw_list):
                    allowed = int((raw or {}).get("allowed", 0))
                    blocked = int((raw or {}).get("blocked", 0))
                    results.append(
                        {
                            "bucket": lbl,
                            "allowed": allowed,
                            "blocked": blocked,
                            "total": allowed + blocked,
                        }
                    )
                return results
            except RedisError:
                pass

        for lbl in bucket_labels:
            mem = self._mem_buckets.get(lbl, {"allowed": 0, "blocked": 0})
            allowed = mem["allowed"]
            blocked = mem["blocked"]
            results.append(
                {
                    "bucket": lbl,
                    "allowed": allowed,
                    "blocked": blocked,
                    "total": allowed + blocked,
                }
            )
        return results

    def subscribe(self) -> asyncio.Queue[str]:
        q: asyncio.Queue[str] = asyncio.Queue(maxsize=32)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[str]) -> None:
        self._subscribers.discard(q)

    def publish_event(self, event_type: str, payload: dict[str, Any]) -> None:
        if not self._subscribers:
            return
        msg = json.dumps({"type": event_type, "data": payload}, default=str)
        for q in list(self._subscribers):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:
                pass

    async def reset(self) -> None:
        self._latencies_ms.clear()
        self._mem_allowed = 0
        self._mem_blocked = 0
        self._mem_tenant_allowed.clear()
        self._mem_tenant_blocked.clear()
        self._mem_buckets.clear()
        if self.redis is not None:
            try:
                keys = ["metrics:totals"]
                async for k in self.redis.scan_iter(match="metrics:*", count=200):
                    keys.append(k)
                if keys:
                    await self.redis.delete(*set(keys))
            except RedisError:
                pass
