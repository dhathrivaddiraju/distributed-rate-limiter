from __future__ import annotations

from typing import Literal
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Gatekeeper — Distributed API Rate Limiter"
    APP_VERSION: str = "1.0.0"
    ENVIRONMENT: str = "development"

    # Database (defaults to async SQLite locally; override with Postgres in Docker/prod)
    DATABASE_URL: str = "sqlite+aiosqlite:///./ratelimiter.db"
    SYNC_DATABASE_URL: str = "sqlite:///./ratelimiter.db"

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"
    USE_FAKE_REDIS: bool = False
    REDIS_SOCKET_TIMEOUT: float = 0.25
    REDIS_CONNECT_TIMEOUT: float = 0.5
    REDIS_CIRCUIT_BREAKER_THRESHOLD: int = 3
    REDIS_CIRCUIT_BREAKER_COOLDOWN_SEC: float = 10.0

    # Rate Limiting Defaults
    RATE_LIMITER_ENABLED: bool = True
    DEFAULT_FAILURE_MODE: Literal["fail_open", "fail_closed"] = "fail_open"
    RULE_CACHE_L1_TTL_SEC: int = 15
    RULE_CACHE_L2_TTL_SEC: int = 120
    REQUIRE_API_KEY_ON_GATEWAY: bool = True

    # Alerting Defaults (N blocks in M minutes)
    DEFAULT_ALERT_THRESHOLD_BLOCKS: int = 20
    DEFAULT_ALERT_WINDOW_MINUTES: int = 5
    ALERT_COOLDOWN_SECONDS: int = 60

    # Demo Seeding
    SEED_DEMO_DATA: bool = True

    # CORS
    CORS_ORIGINS: list[str] = ["http://localhost:3000", "http://localhost:5173", "http://127.0.0.1:5173"]


settings = Settings()
