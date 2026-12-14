from __future__ import annotations

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError


@pytest.mark.asyncio
async def test_middleware_headers_and_429_retry_after(client):
    t = (await client.post("/api/v1/tenants", json={"name": "Starter", "tier": "free"})).json()
    api_key = t["api_key"]
    await client.post(
        "/api/v1/rules",
        json={
            "tenant_id": t["id"],
            "endpoint_pattern": "*",
            "algorithm": "sliding_window",
            "limit": 3,
            "window_seconds": 30,
        },
    )

    # Missing / invalid keys
    assert (await client.get("/api/v1/gateway/ping")).status_code == 401
    assert (
        await client.get("/api/v1/gateway/ping", headers={"X-API-Key": "invalid_key_123"})
    ).status_code == 401

    # 3 allowed calls
    for i in range(3):
        res = await client.get("/api/v1/gateway/ping", headers={"X-API-Key": api_key})
        assert res.status_code == 200
        assert res.headers["x-ratelimit-limit"] == "3"
        assert res.headers["x-ratelimit-remaining"] == str(2 - i)
        assert int(res.headers["x-ratelimit-reset"]) > 0
        assert res.headers["x-ratelimit-algorithm"] == "sliding_window"

    # 4th call blocked with 429 and Retry-After
    blocked = await client.get("/api/v1/gateway/ping", headers={"X-API-Key": api_key})
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) >= 1
    body = blocked.json()
    assert body["error"] == "rate_limit_exceeded"
    assert body["tenant_id"] == t["id"]


@pytest.mark.asyncio
async def test_endpoint_pattern_precedence_and_bearer_auth(client):
    t = (await client.post("/api/v1/tenants", json={"name": "MultiRule", "tier": "pro"})).json()
    api_key = t["api_key"]

    await client.post(
        "/api/v1/rules",
        json={
            "tenant_id": t["id"],
            "endpoint_pattern": "*",
            "algorithm": "token_bucket",
            "limit": 100,
            "window_seconds": 60,
            "burst_capacity": 100,
            "refill_rate": 5.0,
        },
    )
    await client.post(
        "/api/v1/rules",
        json={
            "tenant_id": t["id"],
            "endpoint_pattern": "/api/v1/gateway/infer",
            "algorithm": "sliding_window",
            "limit": 1,
            "window_seconds": 30,
        },
    )

    # /infer uses specific sliding_window rule (limit=1) via Bearer auth
    r1 = await client.post(
        "/api/v1/gateway/infer",
        json={"prompt": "hello"},
        headers={"Authorization": f"Bearer {api_key}"},
    )
    assert r1.status_code == 200
    assert r1.headers["x-ratelimit-algorithm"] == "sliding_window"

    r2 = await client.post(
        "/api/v1/gateway/infer",
        json={"prompt": "hello again"},
        headers={"Authorization": f"Bearer {api_key}"},
    )
    assert r2.status_code == 429

    # /data still falls back to wildcard token_bucket (100 burst)
    r_data = await client.get("/api/v1/gateway/data", headers={"X-API-Key": api_key})
    assert r_data.status_code == 200
    assert r_data.headers["x-ratelimit-algorithm"] == "token_bucket"


@pytest.mark.asyncio
async def test_redis_failure_modes_fail_open_vs_fail_closed(client, test_app, monkeypatch):
    t_open = (await client.post("/api/v1/tenants", json={"name": "OpenTenant", "tier": "free"})).json()
    t_closed = (await client.post("/api/v1/tenants", json={"name": "ClosedTenant", "tier": "pro"})).json()

    await client.post(
        "/api/v1/rules",
        json={
            "tenant_id": t_open["id"],
            "endpoint_pattern": "*",
            "algorithm": "token_bucket",
            "limit": 10,
            "window_seconds": 60,
            "failure_mode": "fail_open",
        },
    )
    await client.post(
        "/api/v1/rules",
        json={
            "tenant_id": t_closed["id"],
            "endpoint_pattern": "*",
            "algorithm": "token_bucket",
            "limit": 10,
            "window_seconds": 60,
            "failure_mode": "fail_closed",
        },
    )

    # Warm up L1 rule cache before simulating Redis outage
    assert (await client.get("/api/v1/gateway/ping", headers={"X-API-Key": t_open["api_key"]})).status_code == 200
    assert (await client.get("/api/v1/gateway/ping", headers={"X-API-Key": t_closed["api_key"]})).status_code == 200

    async def broken_eval(*args, **kwargs):
        raise RedisConnectionError("Simulated Redis outage")

    monkeypatch.setattr(test_app.state.rate_limiter, "_eval_script", broken_eval)

    res_open = await client.get("/api/v1/gateway/ping", headers={"X-API-Key": t_open["api_key"]})
    assert res_open.status_code == 200
    assert res_open.headers["x-ratelimit-status"] == "degraded-fail-open"

    res_closed = await client.get("/api/v1/gateway/ping", headers={"X-API-Key": t_closed["api_key"]})
    assert res_closed.status_code == 429
    assert res_closed.headers["x-ratelimit-status"] == "degraded-fail-closed"
