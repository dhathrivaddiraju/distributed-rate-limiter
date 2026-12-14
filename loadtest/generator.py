from __future__ import annotations

import argparse
import asyncio
import json
import math
import time
from dataclasses import asdict, dataclass, field
from typing import Literal

import httpx

TrafficPattern = Literal["steady", "bursty", "abuse", "mixed"]


@dataclass
class TenantProfile:
    name: str
    api_key: str
    pattern: Literal["steady", "bursty", "abuse"]
    concurrency: int
    requests_per_worker: int
    delay_ms: float = 0.0
    endpoint: str = "/api/v1/gateway/ping"


@dataclass
class LoadSummary:
    pattern: str
    total_requests: int
    allowed_200: int
    blocked_429: int
    other_errors: int
    duration_sec: float
    rps: float
    projected_daily_requests: int
    block_rate_pct: float
    abuse_block_rate_pct: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    mean_ms: float
    per_tenant: dict[str, dict] = field(default_factory=dict)


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, int(math.ceil((pct / 100.0) * len(sorted_vals))) - 1)
    return round(sorted_vals[max(0, idx)], 3)


async def _run_worker(
    client: httpx.AsyncClient,
    profile: TenantProfile,
    latencies: list[float],
    stats: dict[str, int],
) -> None:
    headers = {"X-API-Key": profile.api_key}
    for i in range(profile.requests_per_worker):
        if profile.pattern == "bursty" and i > 0 and i % 15 == 0:
            await asyncio.sleep(0.15)
        elif profile.delay_ms > 0:
            await asyncio.sleep(profile.delay_ms / 1000.0)

        t0 = time.perf_counter()
        try:
            resp = await client.get(profile.endpoint, headers=headers)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            latencies.append(elapsed_ms)
            if resp.status_code == 200:
                stats["allowed"] += 1
            elif resp.status_code == 429:
                stats["blocked"] += 1
            else:
                stats["errors"] += 1
        except Exception:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            latencies.append(elapsed_ms)
            stats["errors"] += 1


async def run_load_test(
    base_url: str,
    profiles: list[TenantProfile],
    pattern_name: str = "mixed",
    transport: httpx.AsyncBaseTransport | None = None,
) -> LoadSummary:
    limits = httpx.Limits(max_connections=500, max_keepalive_connections=200)
    client_kwargs: dict = {"base_url": base_url, "timeout": 10.0, "limits": limits}
    if transport is not None:
        client_kwargs["transport"] = transport

    all_latencies: list[float] = []
    tenant_stats: dict[str, dict] = {}
    tasks: list[asyncio.Task] = []

    async with httpx.AsyncClient(**client_kwargs) as client:
        t_start = time.perf_counter()
        for prof in profiles:
            t_lats: list[float] = []
            t_counts = {"allowed": 0, "blocked": 0, "errors": 0, "pattern": prof.pattern}
            tenant_stats[prof.name] = {"counts": t_counts, "latencies": t_lats}
            for _ in range(prof.concurrency):
                tasks.append(
                    asyncio.create_task(_run_worker(client, prof, t_lats, t_counts))
                )
        await asyncio.gather(*tasks)
        duration = max(0.001, time.perf_counter() - t_start)

    allowed_total = 0
    blocked_total = 0
    errors_total = 0
    abuse_allowed = 0
    abuse_blocked = 0
    per_tenant_summary: dict[str, dict] = {}

    for t_name, data in tenant_stats.items():
        c = data["counts"]
        lats = sorted(data["latencies"])
        all_latencies.extend(lats)
        t_tot = c["allowed"] + c["blocked"] + c["errors"]
        allowed_total += c["allowed"]
        blocked_total += c["blocked"]
        errors_total += c["errors"]
        if c["pattern"] == "abuse":
            abuse_allowed += c["allowed"]
            abuse_blocked += c["blocked"]

        per_tenant_summary[t_name] = {
            "pattern": c["pattern"],
            "total": t_tot,
            "allowed_200": c["allowed"],
            "blocked_429": c["blocked"],
            "errors": c["errors"],
            "block_rate_pct": round((c["blocked"] / t_tot) * 100.0, 2) if t_tot else 0.0,
            "p50_ms": _percentile(lats, 50),
            "p95_ms": _percentile(lats, 95),
            "p99_ms": _percentile(lats, 99),
        }

    all_latencies.sort()
    total = allowed_total + blocked_total + errors_total
    rps = round(total / duration, 2)
    abuse_total = abuse_allowed + abuse_blocked
    abuse_block_pct = round((abuse_blocked / abuse_total) * 100.0, 2) if abuse_total else 0.0

    return LoadSummary(
        pattern=pattern_name,
        total_requests=total,
        allowed_200=allowed_total,
        blocked_429=blocked_total,
        other_errors=errors_total,
        duration_sec=round(duration, 3),
        rps=rps,
        projected_daily_requests=int(rps * 86400),
        block_rate_pct=round((blocked_total / total) * 100.0, 2) if total else 0.0,
        abuse_block_rate_pct=abuse_block_pct,
        p50_ms=_percentile(all_latencies, 50),
        p95_ms=_percentile(all_latencies, 95),
        p99_ms=_percentile(all_latencies, 99),
        mean_ms=round(sum(all_latencies) / len(all_latencies), 3) if all_latencies else 0.0,
        per_tenant=per_tenant_summary,
    )


def default_profiles(pattern: TrafficPattern, scale: int = 1) -> list[TenantProfile]:
    if pattern == "steady":
        return [
            TenantProfile(
                name="Vertex Enterprise AI",
                api_key="gk_demo_ent_10krpm",
                pattern="steady",
                concurrency=10,
                requests_per_worker=40 * scale,
                delay_ms=2.0,
            )
        ]
    if pattern == "bursty":
        return [
            TenantProfile(
                name="Nimbus Pro SaaS",
                api_key="gk_demo_pro_1000rpm",
                pattern="bursty",
                concurrency=20,
                requests_per_worker=25 * scale,
                delay_ms=0.5,
            )
        ]
    if pattern == "abuse":
        return [
            TenantProfile(
                name="Rogue Scraper Bot",
                api_key="gk_demo_abuse_strict",
                pattern="abuse",
                concurrency=25,
                requests_per_worker=40 * scale,
                delay_ms=0.0,
            )
        ]
    return [
        TenantProfile(
            name="Vertex Enterprise AI",
            api_key="gk_demo_ent_10krpm",
            pattern="steady",
            concurrency=12,
            requests_per_worker=40 * scale,
            delay_ms=1.0,
        ),
        TenantProfile(
            name="Nimbus Pro SaaS",
            api_key="gk_demo_pro_1000rpm",
            pattern="bursty",
            concurrency=12,
            requests_per_worker=30 * scale,
            delay_ms=0.5,
        ),
        TenantProfile(
            name="Rogue Scraper Bot",
            api_key="gk_demo_abuse_strict",
            pattern="abuse",
            concurrency=20,
            requests_per_worker=50 * scale,
            delay_ms=0.0,
        ),
    ]


async def _main() -> None:
    parser = argparse.ArgumentParser(description="Gatekeeper async load generator")
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--pattern", choices=["steady", "bursty", "abuse", "mixed"], default="mixed")
    parser.add_argument("--scale", type=int, default=1)
    args = parser.parse_args()

    profiles = default_profiles(args.pattern, scale=args.scale)
    summary = await run_load_test(args.base_url, profiles, pattern_name=args.pattern)
    print(json.dumps(asdict(summary), indent=2))


if __name__ == "__main__":
    asyncio.run(_main())
