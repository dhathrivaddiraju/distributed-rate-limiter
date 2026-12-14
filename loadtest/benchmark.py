from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import socket
import subprocess
import sys
import time
from dataclasses import asdict
from pathlib import Path

import httpx

logging.getLogger("httpx").setLevel(logging.WARNING)

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from loadtest.generator import TenantProfile, run_load_test


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


async def _setup_benchmark_tenants(client: httpx.AsyncClient) -> list[TenantProfile]:
    """Ensure clean benchmark tenants with deterministic quotas exist."""
    suffix = str(int(time.time()))[-5:]
    tenants_spec = [
        {
            "name": f"Bench Enterprise Steady {suffix}",
            "tier": "enterprise",
            "algorithm": "token_bucket",
            "limit": 100000,
            "window_seconds": 60,
            "burst_capacity": 50000,
            "refill_rate": 5000.0,
            "pattern": "steady",
            "concurrency": 6,
            "requests_per_worker": 120,
            "delay_ms": 1.0,
        },
        {
            "name": f"Bench Pro Bursty {suffix}",
            "tier": "pro",
            "algorithm": "token_bucket",
            "limit": 300,
            "window_seconds": 60,
            "burst_capacity": 80,
            "refill_rate": 5.0,
            "pattern": "bursty",
            "concurrency": 6,
            "requests_per_worker": 50,
            "delay_ms": 0.5,
        },
        {
            "name": f"Bench Abusive Flood {suffix}",
            "tier": "free",
            "algorithm": "sliding_window",
            "limit": 20,
            "window_seconds": 60,
            "burst_capacity": 20,
            "refill_rate": 0.5,
            "pattern": "abuse",
            "concurrency": 10,
            "requests_per_worker": 80,
            "delay_ms": 0.0,
        },
    ]

    profiles: list[TenantProfile] = []
    for spec in tenants_spec:
        t = (
            await client.post(
                "/api/v1/tenants",
                json={"name": spec["name"], "tier": spec["tier"]},
            )
        ).json()
        await client.post(
            "/api/v1/rules",
            json={
                "tenant_id": t["id"],
                "endpoint_pattern": "*",
                "algorithm": spec["algorithm"],
                "limit": spec["limit"],
                "window_seconds": spec["window_seconds"],
                "burst_capacity": spec["burst_capacity"],
                "refill_rate": spec["refill_rate"],
                "failure_mode": "fail_open",
            },
        )
        profiles.append(
            TenantProfile(
                name=spec["name"],
                api_key=t["api_key"],
                pattern=spec["pattern"],  # type: ignore[arg-type]
                concurrency=spec["concurrency"],
                requests_per_worker=spec["requests_per_worker"],
                delay_ms=spec["delay_ms"],
            )
        )
    return profiles


async def _execute_ab_benchmark(base_url: str) -> dict:
    async with httpx.AsyncClient(base_url=base_url, timeout=15.0) as admin:
        profiles = await _setup_benchmark_tenants(admin)

        # Warm up rule cache using Limiter OFF so quotas remain 100% untouched
        await admin.post("/api/v1/metrics/limiter-toggle", json={"enabled": False})
        for p in profiles:
            await admin.get("/api/v1/gateway/ping", headers={"X-API-Key": p.api_key})

        # 1. Baseline: Limiter OFF
        baseline = await run_load_test(base_url, profiles, pattern_name="baseline_off")

        # 2. Enforced: Limiter ON
        await admin.post("/api/v1/metrics/reset")
        await admin.post("/api/v1/metrics/limiter-toggle", json={"enabled": True})
        enforced = await run_load_test(base_url, profiles, pattern_name="enforced_on")

        # 3. Single-stream latency overhead measurement (Limiter ON vs OFF sequentially)
        seq_off_lats: list[float] = []
        seq_on_lats: list[float] = []
        ent_key = profiles[0].api_key

        await admin.post("/api/v1/metrics/limiter-toggle", json={"enabled": False})
        for _ in range(150):
            t0 = time.perf_counter()
            await admin.get("/api/v1/gateway/ping", headers={"X-API-Key": ent_key})
            seq_off_lats.append((time.perf_counter() - t0) * 1000.0)

        await admin.post("/api/v1/metrics/limiter-toggle", json={"enabled": True})
        for _ in range(150):
            t0 = time.perf_counter()
            await admin.get("/api/v1/gateway/ping", headers={"X-API-Key": ent_key})
            seq_on_lats.append((time.perf_counter() - t0) * 1000.0)

        await asyncio.sleep(0.25)
        overview = (await admin.get("/api/v1/metrics/overview")).json()

    seq_off_lats.sort()
    seq_on_lats.sort()

    def pct(arr: list[float], p: float) -> float:
        idx = min(len(arr) - 1, int((p / 100.0) * (len(arr) - 1)))
        return round(arr[idx], 3)

    sequential_overhead = {
        "off_p50_ms": pct(seq_off_lats, 50),
        "off_p95_ms": pct(seq_off_lats, 95),
        "off_p99_ms": pct(seq_off_lats, 99),
        "on_p50_ms": pct(seq_on_lats, 50),
        "on_p95_ms": pct(seq_on_lats, 95),
        "on_p99_ms": pct(seq_on_lats, 99),
        "p50_overhead_ms": round(pct(seq_on_lats, 50) - pct(seq_off_lats, 50), 3),
        "p95_overhead_ms": round(pct(seq_on_lats, 95) - pct(seq_off_lats, 95), 3),
        "p99_overhead_ms": round(pct(seq_on_lats, 99) - pct(seq_off_lats, 99), 3),
    }

    overhead = {
        "p50_delta_ms": round(enforced.p50_ms - baseline.p50_ms, 3),
        "p95_delta_ms": round(enforced.p95_ms - baseline.p95_ms, 3),
        "p99_delta_ms": round(enforced.p99_ms - baseline.p99_ms, 3),
        "internal_avg_ms": overview["avg_overhead_ms"],
        "internal_p95_ms": overview["p95_overhead_ms"],
        "sequential_http": sequential_overhead,
    }

    return {
        "baseline_limiter_off": asdict(baseline),
        "enforced_limiter_on": asdict(enforced),
        "overhead": overhead,
        "overview": overview,
    }


async def run_with_managed_server(base_url: str | None) -> dict:
    if base_url:
        return await _execute_ab_benchmark(base_url)

    port = _find_free_port()
    db_file = ROOT_DIR / "loadtest" / f"bench_{port}.db"
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    env["SYNC_DATABASE_URL"] = f"sqlite:///{db_file.as_posix()}"
    env["USE_FAKE_REDIS"] = "true"
    env["SEED_DEMO_DATA"] = "true"

    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=str(BACKEND_DIR),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    url = f"http://127.0.0.1:{port}"
    try:
        async with httpx.AsyncClient() as probe:
            for _ in range(40):
                try:
                    r = await probe.get(f"{url}/health", timeout=0.5)
                    if r.status_code == 200:
                        break
                except Exception:
                    await asyncio.sleep(0.15)
            else:
                raise RuntimeError("Timed out waiting for local uvicorn benchmark server")

        return await _execute_ab_benchmark(url)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        for suffix in ("", "-wal", "-shm"):
            p = Path(f"{db_file}{suffix}")
            try:
                if p.exists():
                    p.unlink()
            except PermissionError:
                pass


def main() -> None:
    parser = argparse.ArgumentParser(description="Gatekeeper Limiter ON vs OFF Benchmark")
    parser.add_argument("--base-url", default=None, help="Live server URL (e.g. http://localhost:8000)")
    parser.add_argument(
        "--output",
        default=str(ROOT_DIR / "loadtest" / "results" / "benchmark_latest.json"),
    )
    args = parser.parse_args()

    report = asyncio.run(run_with_managed_server(args.base_url))

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    b = report["baseline_limiter_off"]
    e = report["enforced_limiter_on"]
    o = report["overhead"]
    seq = o["sequential_http"]
    print("\n=== Gatekeeper Benchmark Summary ===")
    print(f"Baseline (OFF): {b['total_requests']} reqs | {b['rps']} RPS | p50={b['p50_ms']}ms p95={b['p95_ms']}ms p99={b['p99_ms']}ms")
    print(f"Enforced (ON):  {e['total_requests']} reqs | {e['rps']} RPS | p50={e['p50_ms']}ms p95={e['p95_ms']}ms p99={e['p99_ms']}ms")
    print(f"Projected Daily Throughput: {e['projected_daily_requests']:,} req/day")
    print(f"Abusive Tenant Block Rate:  {e['abuse_block_rate_pct']}%")
    print(f"Middleware Internal Overhead: avg={o['internal_avg_ms']}ms, p95={o['internal_p95_ms']}ms")
    print(
        f"Sequential HTTP Latency Overhead (ON - OFF): "
        f"p50=+{seq['p50_overhead_ms']}ms, p95=+{seq['p95_overhead_ms']}ms, p99=+{seq['p99_overhead_ms']}ms"
    )
    print(f"Saved full JSON to: {out_path}\n")


if __name__ == "__main__":
    main()
