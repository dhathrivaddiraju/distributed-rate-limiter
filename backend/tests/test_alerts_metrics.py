from __future__ import annotations

import asyncio

import pytest


@pytest.mark.asyncio
async def test_breach_logging_alert_trigger_and_metrics(client):
    t = (await client.post("/api/v1/tenants", json={"name": "NoisyTenant", "tier": "free"})).json()
    api_key = t["api_key"]

    await client.post(
        "/api/v1/rules",
        json={
            "tenant_id": t["id"],
            "endpoint_pattern": "*",
            "algorithm": "sliding_window",
            "limit": 2,
            "window_seconds": 60,
        },
    )

    # Alert rule: trigger when tenant exceeds 3 blocks in 5 minutes
    alert_rule = (
        await client.post(
            "/api/v1/alerts/rules",
            json={
                "name": "Noisy Tenant Spike",
                "tenant_id": t["id"],
                "block_threshold": 3,
                "window_minutes": 5,
            },
        )
    ).json()
    assert alert_rule["block_threshold"] == 3

    # 2 allowed + 4 blocked
    statuses = []
    for _ in range(6):
        r = await client.get("/api/v1/gateway/ping", headers={"X-API-Key": api_key})
        statuses.append(r.status_code)

    assert statuses == [200, 200, 429, 429, 429, 429]

    # Wait briefly for async background breach tasks to finish committing
    await asyncio.sleep(0.15)

    breaches = (await client.get(f"/api/v1/metrics/breaches?tenant_id={t['id']}")).json()
    assert len(breaches) == 4
    assert breaches[0]["algorithm"] == "sliding_window"

    overview = (await client.get("/api/v1/metrics/overview")).json()
    assert overview["allowed_requests"] == 2
    assert overview["blocked_requests"] == 4
    assert overview["active_alerts"] >= 1

    offenders = (await client.get("/api/v1/metrics/top-offenders")).json()
    assert len(offenders) == 1
    assert offenders[0]["tenant_name"] == "NoisyTenant"
    assert offenders[0]["blocked_requests"] == 4

    alerts = (await client.get("/api/v1/alerts/events?status=active")).json()
    assert len(alerts) == 1
    assert alerts[0]["blocks_observed"] >= 3

    ack = await client.post(f"/api/v1/alerts/events/{alerts[0]['id']}/acknowledge")
    assert ack.status_code == 200
    assert ack.json()["status"] == "acknowledged"

    prom = await client.get("/metrics")
    assert prom.status_code == 200
    assert 'gatekeeper_requests_total{decision="blocked"} 4' in prom.text
