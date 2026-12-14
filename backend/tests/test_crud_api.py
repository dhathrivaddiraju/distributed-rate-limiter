from __future__ import annotations

import pytest


@pytest.mark.asyncio
async def test_tenant_and_rule_crud_and_key_rotation(client):
    # Create tenant
    resp = await client.post(
        "/api/v1/tenants",
        json={"name": "Alpha Corp", "tier": "pro"},
    )
    assert resp.status_code == 201
    tenant = resp.json()
    tenant_id = tenant["id"]
    orig_key = tenant["api_key"]
    assert orig_key.startswith("gk_pro_")

    # Duplicate name -> 409
    dup_resp = await client.post("/api/v1/tenants", json={"name": "Alpha Corp", "tier": "free"})
    assert dup_resp.status_code == 409

    # Create wildcard rule
    rule_resp = await client.post(
        "/api/v1/rules",
        json={
            "tenant_id": tenant_id,
            "endpoint_pattern": "*",
            "algorithm": "token_bucket",
            "limit": 100,
            "window_seconds": 60,
            "burst_capacity": 50,
            "refill_rate": 2.0,
            "failure_mode": "fail_open",
        },
    )
    assert rule_resp.status_code == 201
    rule = rule_resp.json()
    assert rule["burst_capacity"] == 50

    # Create endpoint-specific sliding window rule
    specific_resp = await client.post(
        "/api/v1/rules",
        json={
            "tenant_id": tenant_id,
            "endpoint_pattern": "/api/v1/gateway/infer",
            "algorithm": "sliding_window",
            "limit": 5,
            "window_seconds": 30,
            "failure_mode": "fail_closed",
        },
    )
    assert specific_resp.status_code == 201

    # Hit /gateway/ping with original key -> succeeds
    ping = await client.get("/api/v1/gateway/ping", headers={"X-API-Key": orig_key})
    assert ping.status_code == 200
    assert ping.headers["x-ratelimit-algorithm"] == "token_bucket"

    # Rotate key -> old key becomes invalid (401), new key works immediately (cache invalidated)
    rot = await client.post(f"/api/v1/tenants/{tenant_id}/rotate-key")
    assert rot.status_code == 200
    new_key = rot.json()["api_key"]
    assert new_key != orig_key

    old_ping = await client.get("/api/v1/gateway/ping", headers={"X-API-Key": orig_key})
    assert old_ping.status_code == 401

    new_ping = await client.get("/api/v1/gateway/ping", headers={"X-API-Key": new_key})
    assert new_ping.status_code == 200

    # Update rule & verify deletion
    upd = await client.patch(f"/api/v1/rules/{rule['id']}", json={"limit": 200, "burst_capacity": 75})
    assert upd.status_code == 200
    assert upd.json()["burst_capacity"] == 75

    del_rule = await client.delete(f"/api/v1/rules/{rule['id']}")
    assert del_rule.status_code == 204

    del_tenant = await client.delete(f"/api/v1/tenants/{tenant_id}")
    assert del_tenant.status_code == 204
