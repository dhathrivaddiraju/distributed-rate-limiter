from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import api_router
from app.api.v1.health import router as health_router
from app.config import settings
from app.database import AsyncSessionLocal, init_db
from app.middleware.rate_limit import RateLimitMiddleware
from app.services.breach_logger import BreachLoggerService
from app.services.metrics_store import MetricsStore
from app.services.rate_limiter import RateLimiterEngine
from app.services.redis_client import RedisCircuitBreaker, create_redis_client
from app.services.rule_cache import RuleCacheService
from app.services.seed import seed_demo_data

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
)
logger = logging.getLogger("gatekeeper")


def create_app(
    *,
    redis_client_override: Any = None,
    session_factory_override: Any = None,
    seed_override: bool | None = None,
) -> FastAPI:
    session_factory = session_factory_override or AsyncSessionLocal

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        await init_db()
        should_seed = settings.SEED_DEMO_DATA if seed_override is None else seed_override
        if should_seed:
            await seed_demo_data(session_factory)

        redis_client = (
            redis_client_override
            if redis_client_override is not None
            else await create_redis_client()
        )
        breaker = RedisCircuitBreaker(
            threshold=settings.REDIS_CIRCUIT_BREAKER_THRESHOLD,
            cooldown_sec=settings.REDIS_CIRCUIT_BREAKER_COOLDOWN_SEC,
        )
        rate_limiter = RateLimiterEngine(redis_client=redis_client, circuit_breaker=breaker)
        await rate_limiter.load_scripts()

        rule_cache = RuleCacheService(
            session_factory=session_factory,
            redis_client=redis_client,
        )
        metrics_store = MetricsStore(redis_client=redis_client)
        breach_logger = BreachLoggerService(
            session_factory=session_factory,
            metrics_store=metrics_store,
        )
        breach_logger.start()

        application.state.redis = redis_client
        application.state.rate_limiter = rate_limiter
        application.state.rule_cache = rule_cache
        application.state.metrics_store = metrics_store
        application.state.breach_logger = breach_logger
        application.state.limiter_enabled = settings.RATE_LIMITER_ENABLED

        logger.info(
            "Gatekeeper started (env=%s, failure_mode=%s, fake_redis=%s)",
            settings.ENVIRONMENT,
            settings.DEFAULT_FAILURE_MODE,
            settings.USE_FAKE_REDIS,
        )
        try:
            yield
        finally:
            await breach_logger.stop()
            if redis_client is not None and redis_client_override is None:
                try:
                    await redis_client.aclose()
                except Exception:
                    pass

    application = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description="Multi-tenant Distributed API Rate Limiter powered by Redis Lua scripts, FastAPI, and PostgreSQL.",
        lifespan=lifespan,
    )

    application.add_middleware(RateLimitMiddleware, protected_prefix="/api/v1/gateway")
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[
            "X-RateLimit-Limit",
            "X-RateLimit-Remaining",
            "X-RateLimit-Reset",
            "X-RateLimit-Algorithm",
            "X-RateLimit-Status",
            "X-RateLimit-Overhead-Ms",
            "Retry-After",
        ],
    )

    application.include_router(health_router)
    application.include_router(api_router, prefix="/api/v1")
    return application


app = create_app()
