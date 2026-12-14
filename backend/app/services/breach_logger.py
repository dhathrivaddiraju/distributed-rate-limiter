from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import settings
from app.models.alert import AlertEvent, AlertRule
from app.models.breach import BreachEvent
from app.services.metrics_store import MetricsStore

logger = logging.getLogger(__name__)


class BreachLoggerService:
    """
    Non-blocking batched async breach logger & alert evaluator.

    Instead of opening a Postgres/SQLite transaction on every single 429 spike,
    breach events are queued in memory (<1us) and flushed in batches by a background
    worker, preventing connection-pool exhaustion during DDoS floods.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        metrics_store: MetricsStore,
        batch_size: int = 100,
        flush_interval_sec: float = 0.04,
    ) -> None:
        self.session_factory = session_factory
        self.metrics_store = metrics_store
        self.batch_size = batch_size
        self.flush_interval_sec = flush_interval_sec
        self._queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=10_000)
        self._worker_task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()

    def start(self) -> None:
        if self._worker_task is None or self._worker_task.done():
            self._stop_event.clear()
            self._worker_task = asyncio.create_task(self._run_worker())

    async def stop(self) -> None:
        self._stop_event.set()
        if self._worker_task is not None:
            try:
                await asyncio.wait_for(self._worker_task, timeout=2.0)
            except asyncio.TimeoutError:
                self._worker_task.cancel()
            self._worker_task = None
        await self.flush_pending()

    def enqueue_breach(
        self,
        *,
        tenant_id: str,
        tenant_name: str,
        rule_id: str | None,
        endpoint: str,
        method: str,
        algorithm: str,
        reason: str,
        client_ip: str | None,
        retry_after: float,
    ) -> None:
        now = datetime.now(timezone.utc)
        item = {
            "tenant_id": tenant_id,
            "tenant_name": tenant_name,
            "rule_id": rule_id,
            "endpoint": endpoint,
            "method": method,
            "algorithm": algorithm,
            "reason": reason,
            "client_ip": client_ip,
            "retry_after": retry_after,
            "timestamp": now,
        }
        try:
            self._queue.put_nowait(item)
        except asyncio.QueueFull:
            # Drop oldest sample if flood exceeds 10k buffered events to protect memory
            try:
                self._queue.get_nowait()
                self._queue.put_nowait(item)
            except Exception:
                pass

    async def log_breach_and_evaluate_alerts(self, **kwargs: Any) -> None:
        """Backward-compatible wrapper: enqueues immediately if worker is running, else writes directly."""
        if self._worker_task is not None and not self._worker_task.done():
            self.enqueue_breach(**kwargs)
            return
        await self._write_batch([{**kwargs, "timestamp": datetime.now(timezone.utc)}])

    async def _run_worker(self) -> None:
        while not self._stop_event.is_set() or not self._queue.empty():
            batch: list[dict[str, Any]] = []
            try:
                first = await asyncio.wait_for(
                    self._queue.get(), timeout=self.flush_interval_sec
                )
                batch.append(first)
                while len(batch) < self.batch_size:
                    try:
                        batch.append(self._queue.get_nowait())
                    except asyncio.QueueEmpty:
                        break
            except asyncio.TimeoutError:
                pass

            if batch:
                await self._write_batch(batch)

    async def flush_pending(self) -> None:
        batch: list[dict[str, Any]] = []
        while not self._queue.empty():
            try:
                batch.append(self._queue.get_nowait())
            except asyncio.QueueEmpty:
                break
            if len(batch) >= self.batch_size:
                await self._write_batch(batch)
                batch = []
        if batch:
            await self._write_batch(batch)

    async def _write_batch(self, batch: list[dict[str, Any]]) -> None:
        try:
            async with self.session_factory() as session:
                events = [
                    BreachEvent(
                        tenant_id=item["tenant_id"],
                        rule_id=item["rule_id"],
                        timestamp=item["timestamp"],
                        endpoint=item["endpoint"],
                        method=item["method"],
                        algorithm=item["algorithm"],
                        reason=item["reason"],
                        client_ip=item["client_ip"],
                        retry_after=item["retry_after"],
                    )
                    for item in batch
                ]
                session.add_all(events)
                await session.flush()

                # Publish only latest few events per batch to keep SSE crisp
                for ev, item in zip(events[-5:], batch[-5:]):
                    self.metrics_store.publish_event(
                        "breach",
                        {
                            "id": ev.id,
                            "tenant_id": item["tenant_id"],
                            "tenant_name": item["tenant_name"],
                            "endpoint": item["endpoint"],
                            "method": item["method"],
                            "algorithm": item["algorithm"],
                            "reason": item["reason"],
                            "retry_after": item["retry_after"],
                            "timestamp": item["timestamp"].isoformat(),
                        },
                    )

                # Evaluate alert rules once per unique tenant in batch
                seen_tenants: dict[str, str] = {}
                for item in batch:
                    seen_tenants[item["tenant_id"]] = item["tenant_name"]

                now = datetime.now(timezone.utc)
                for tid, tname in seen_tenants.items():
                    await self._evaluate_alert_rules(
                        session=session,
                        tenant_id=tid,
                        tenant_name=tname,
                        now=now,
                    )

                await session.commit()
        except Exception as exc:
            logger.exception("Failed to flush breach batch (%d items): %s", len(batch), exc)

    async def _evaluate_alert_rules(
        self,
        *,
        session: AsyncSession,
        tenant_id: str,
        tenant_name: str,
        now: datetime,
    ) -> None:
        stmt = select(AlertRule).where(
            AlertRule.is_enabled.is_(True),
            (AlertRule.tenant_id == tenant_id) | (AlertRule.tenant_id.is_(None)),
        )
        rules = list((await session.execute(stmt)).scalars().all())
        if not rules:
            return

        for rule in rules:
            window_start = now - timedelta(minutes=rule.window_minutes)
            count_stmt = select(func.count(BreachEvent.id)).where(
                BreachEvent.tenant_id == tenant_id,
                BreachEvent.timestamp >= window_start,
            )
            blocks_observed = int((await session.execute(count_stmt)).scalar_one() or 0)
            if blocks_observed < rule.block_threshold:
                continue

            cooldown_since = now - timedelta(seconds=settings.ALERT_COOLDOWN_SECONDS)
            existing_stmt = select(AlertEvent.id).where(
                AlertEvent.alert_rule_id == rule.id,
                AlertEvent.tenant_id == tenant_id,
                AlertEvent.status == "active",
                AlertEvent.triggered_at >= cooldown_since,
            )
            existing = (await session.execute(existing_stmt)).scalar_one_or_none()
            if existing is not None:
                continue

            msg = (
                f"Tenant '{tenant_name}' exceeded {rule.block_threshold} blocked requests "
                f"({blocks_observed} blocks observed in last {rule.window_minutes}m)."
            )
            webhook_ok = False
            if rule.webhook_url:
                webhook_ok = await self._send_webhook(
                    rule.webhook_url,
                    {
                        "event": "rate_limit_breach_alert",
                        "alert_rule": rule.name,
                        "tenant_id": tenant_id,
                        "tenant_name": tenant_name,
                        "blocks_observed": blocks_observed,
                        "threshold": rule.block_threshold,
                        "window_minutes": rule.window_minutes,
                        "triggered_at": now.isoformat(),
                        "message": msg,
                    },
                )

            alert = AlertEvent(
                alert_rule_id=rule.id,
                tenant_id=tenant_id,
                tenant_name=tenant_name,
                blocks_observed=blocks_observed,
                threshold=rule.block_threshold,
                window_minutes=rule.window_minutes,
                status="active",
                message=msg,
                webhook_delivered=webhook_ok,
                triggered_at=now,
            )
            session.add(alert)
            await session.flush()

            self.metrics_store.publish_event(
                "alert",
                {
                    "id": alert.id,
                    "tenant_id": tenant_id,
                    "tenant_name": tenant_name,
                    "blocks_observed": blocks_observed,
                    "threshold": rule.block_threshold,
                    "window_minutes": rule.window_minutes,
                    "message": msg,
                    "triggered_at": now.isoformat(),
                },
            )

    @staticmethod
    async def _send_webhook(url: str, payload: dict) -> bool:
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                resp = await client.post(url, json=payload)
                return 200 <= resp.status_code < 300
        except Exception as exc:
            logger.warning("Webhook alert delivery failed for %s: %s", url, exc)
            return False
