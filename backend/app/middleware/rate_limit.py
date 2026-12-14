from __future__ import annotations

import asyncio
import json
import math
import time
from typing import Any

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import settings
from app.services.breach_logger import BreachLoggerService
from app.services.metrics_store import MetricsStore
from app.services.rate_limiter import RateLimiterEngine
from app.services.rule_cache import RuleCacheService


class RateLimitMiddleware:
    """
    Pure ASGI rate-limiting middleware protecting `/api/v1/gateway/*` routes.

    Why pure ASGI instead of BaseHTTPMiddleware?
    - Zero request/response body buffering overhead (critical for <5ms p99 latency)
    - Full compatibility with SSE streams and non-blocking asyncio breach logging
    """

    def __init__(
        self,
        app: ASGIApp,
        protected_prefix: str = "/api/v1/gateway",
    ) -> None:
        self.app = app
        self.protected_prefix = protected_prefix
        self._background_tasks: set[asyncio.Task[Any]] = set()

    @staticmethod
    def _extract_api_key(headers: Headers) -> str | None:
        key = headers.get("x-api-key")
        if key:
            return key.strip()
        auth = headers.get("authorization")
        if auth and auth.lower().startswith("bearer "):
            return auth[7:].strip()
        return None

    @staticmethod
    async def _send_json(
        send: Send,
        status_code: int,
        payload: dict[str, Any],
        extra_headers: list[tuple[bytes, bytes]] | None = None,
    ) -> None:
        body = json.dumps(payload).encode("utf-8")
        headers: list[tuple[bytes, bytes]] = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode("ascii")),
        ]
        if extra_headers:
            headers.extend(extra_headers)
        await send({"type": "http.response.start", "status": status_code, "headers": headers})
        await send({"type": "http.response.body", "body": body})

    def _spawn_breach_task(self, coro: Any) -> None:
        task = asyncio.create_task(coro)
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path: str = scope.get("path", "")
        if not path.startswith(self.protected_prefix):
            await self.app(scope, receive, send)
            return

        app_obj = scope.get("app")
        state = getattr(app_obj, "state", None)
        if state is None:
            await self.app(scope, receive, send)
            return

        # Allow runtime toggling for benchmark comparisons (Limiter ON vs OFF)
        if not getattr(state, "limiter_enabled", settings.RATE_LIMITER_ENABLED):
            await self.app(scope, receive, send)
            return

        t0 = time.perf_counter()
        headers = Headers(scope=scope)
        api_key = self._extract_api_key(headers)

        if not api_key:
            await self._send_json(
                send,
                401,
                {
                    "error": "missing_api_key",
                    "message": "Provide a valid API key via X-API-Key or Authorization: Bearer.",
                },
            )
            return

        rule_cache: RuleCacheService = state.rule_cache
        engine: RateLimiterEngine = state.rate_limiter
        metrics_store: MetricsStore = state.metrics_store
        breach_logger: BreachLoggerService = state.breach_logger

        tenant = await rule_cache.get_tenant_by_api_key(api_key)
        if tenant is None:
            await self._send_json(
                send,
                401,
                {"error": "invalid_api_key", "message": "Unknown API key."},
            )
            return

        if not tenant.is_active:
            await self._send_json(
                send,
                403,
                {"error": "tenant_suspended", "message": f"Tenant '{tenant.tenant_name}' is inactive."},
            )
            return

        rule = rule_cache.match_rule(tenant.rules, path)
        if rule is None:
            await self.app(scope, receive, send)
            return

        endpoint_key = path if rule.endpoint_pattern != "*" else "*"
        decision = await engine.check_rate_limit(
            tenant_id=tenant.tenant_id,
            endpoint_key=endpoint_key,
            algorithm=rule.algorithm,
            limit=rule.limit,
            window_seconds=rule.window_seconds,
            burst_capacity=rule.burst_capacity,
            refill_rate=rule.refill_rate,
            failure_mode=rule.failure_mode or settings.DEFAULT_FAILURE_MODE,
        )

        overhead_ms = (time.perf_counter() - t0) * 1000.0
        await metrics_store.record_decision(
            tenant_id=tenant.tenant_id,
            allowed=decision.allowed,
            overhead_ms=overhead_ms,
        )

        rate_headers: list[tuple[bytes, bytes]] = [
            (b"x-ratelimit-limit", str(decision.limit).encode("ascii")),
            (b"x-ratelimit-remaining", str(decision.remaining).encode("ascii")),
            (b"x-ratelimit-reset", str(decision.reset_epoch).encode("ascii")),
            (b"x-ratelimit-algorithm", decision.algorithm.encode("ascii")),
            (b"x-ratelimit-status", decision.status_label.encode("ascii")),
            (b"x-ratelimit-overhead-ms", f"{overhead_ms:.3f}".encode("ascii")),
        ]

        if not decision.allowed:
            retry_int = max(1, int(math.ceil(decision.retry_after_sec)))
            rate_headers.append((b"retry-after", str(retry_int).encode("ascii")))

            client = scope.get("client")
            client_ip = client[0] if client else None
            method = scope.get("method", "GET")
            reason = (
                "redis_unavailable_fail_closed"
                if decision.degraded
                else f"rate_limit_exceeded_{decision.algorithm}"
            )

            breach_logger.enqueue_breach(
                tenant_id=tenant.tenant_id,
                tenant_name=tenant.tenant_name,
                rule_id=rule.id,
                endpoint=path,
                method=method,
                algorithm=decision.algorithm,
                reason=reason,
                client_ip=client_ip,
                retry_after=decision.retry_after_sec,
            )

            await self._send_json(
                send,
                429,
                {
                    "error": "rate_limit_exceeded",
                    "message": "Too Many Requests. Please slow down and honor Retry-After.",
                    "tenant_id": tenant.tenant_id,
                    "tenant_name": tenant.tenant_name,
                    "algorithm": decision.algorithm,
                    "limit": decision.limit,
                    "retry_after_seconds": retry_int,
                    "status": decision.status_label,
                },
                extra_headers=rate_headers,
            )
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                hdrs = MutableHeaders(scope=message)
                for k_bytes, v_bytes in rate_headers:
                    hdrs[k_bytes.decode("ascii")] = v_bytes.decode("ascii")
            await send(message)

        await self.app(scope, receive, send_with_headers)
