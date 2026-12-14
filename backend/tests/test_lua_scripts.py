from __future__ import annotations

import asyncio

import pytest

from app.services.rate_limiter import RateLimiterEngine


@pytest.mark.asyncio
async def test_token_bucket_burst_refill_and_reject(fake_redis):
    engine = RateLimiterEngine(redis_client=fake_redis)
    await engine.load_scripts()

    # Burst capacity 5, refill 5 tokens/sec
    for idx in range(5):
        dec = await engine.check_rate_limit(
            tenant_id="t1",
            endpoint_key="*",
            algorithm="token_bucket",
            limit=5,
            window_seconds=1,
            burst_capacity=5,
            refill_rate=5.0,
        )
        assert dec.allowed is True
        assert dec.remaining == 4 - idx

    # 6th immediate call must be rejected with positive retry_after
    blocked = await engine.check_rate_limit(
        tenant_id="t1",
        endpoint_key="*",
        algorithm="token_bucket",
        limit=5,
        window_seconds=1,
        burst_capacity=5,
        refill_rate=5.0,
    )
    assert blocked.allowed is False
    assert blocked.remaining == 0
    assert blocked.retry_after_sec > 0

    # Wait 0.45s -> ~2.25 tokens refilled -> at least 2 calls allowed
    await asyncio.sleep(0.45)
    after_refill = await engine.check_rate_limit(
        tenant_id="t1",
        endpoint_key="*",
        algorithm="token_bucket",
        limit=5,
        window_seconds=1,
        burst_capacity=5,
        refill_rate=5.0,
    )
    assert after_refill.allowed is True


@pytest.mark.asyncio
async def test_sliding_window_strict_quota_and_expiry(fake_redis):
    engine = RateLimiterEngine(redis_client=fake_redis)
    await engine.load_scripts()

    # Strict 4 requests per 1 second window
    for idx in range(4):
        dec = await engine.check_rate_limit(
            tenant_id="t_sw",
            endpoint_key="/api/v1/gateway/infer",
            algorithm="sliding_window",
            limit=4,
            window_seconds=1,
            burst_capacity=4,
            refill_rate=4.0,
        )
        assert dec.allowed is True
        assert dec.remaining == 3 - idx

    blocked = await engine.check_rate_limit(
        tenant_id="t_sw",
        endpoint_key="/api/v1/gateway/infer",
        algorithm="sliding_window",
        limit=4,
        window_seconds=1,
        burst_capacity=4,
        refill_rate=4.0,
    )
    assert blocked.allowed is False
    assert blocked.remaining == 0
    assert blocked.retry_after_sec > 0

    # Wait > 1.05s for the 1s sliding window to clear
    await asyncio.sleep(1.08)
    recovered = await engine.check_rate_limit(
        tenant_id="t_sw",
        endpoint_key="/api/v1/gateway/infer",
        algorithm="sliding_window",
        limit=4,
        window_seconds=1,
        burst_capacity=4,
        refill_rate=4.0,
    )
    assert recovered.allowed is True
    assert recovered.remaining == 3


@pytest.mark.asyncio
async def test_token_bucket_concurrency_atomicity(fake_redis):
    """Fire 200 concurrent requests against capacity=25; Lua atomicity must allow exactly 25."""
    engine = RateLimiterEngine(redis_client=fake_redis)
    await engine.load_scripts()

    async def hit():
        return await engine.check_rate_limit(
            tenant_id="concurrent_tb",
            endpoint_key="*",
            algorithm="token_bucket",
            limit=25,
            window_seconds=60,
            burst_capacity=25,
            refill_rate=0.001,  # negligible refill during test
        )

    decisions = await asyncio.gather(*[hit() for _ in range(200)])
    allowed_count = sum(1 for d in decisions if d.allowed)
    blocked_count = sum(1 for d in decisions if not d.allowed)
    assert allowed_count == 25
    assert blocked_count == 175


@pytest.mark.asyncio
async def test_sliding_window_concurrency_atomicity(fake_redis):
    """Fire 200 concurrent requests against limit=30; Lua ZSET must allow exactly 30."""
    engine = RateLimiterEngine(redis_client=fake_redis)
    await engine.load_scripts()

    async def hit():
        return await engine.check_rate_limit(
            tenant_id="concurrent_sw",
            endpoint_key="/api/v1/gateway/data",
            algorithm="sliding_window",
            limit=30,
            window_seconds=60,
            burst_capacity=30,
            refill_rate=0.5,
        )

    decisions = await asyncio.gather(*[hit() for _ in range(200)])
    allowed_count = sum(1 for d in decisions if d.allowed)
    blocked_count = sum(1 for d in decisions if not d.allowed)
    assert allowed_count == 30
    assert blocked_count == 170


@pytest.mark.asyncio
async def test_noscript_recovery_after_script_flush(fake_redis):
    engine = RateLimiterEngine(redis_client=fake_redis)
    await engine.load_scripts()

    # Flush Redis script cache to simulate Redis restart
    await fake_redis.script_flush()

    dec = await engine.check_rate_limit(
        tenant_id="t_flush",
        endpoint_key="*",
        algorithm="token_bucket",
        limit=10,
        window_seconds=60,
        burst_capacity=10,
        refill_rate=1.0,
    )
    assert dec.allowed is True
    assert dec.remaining == 9
