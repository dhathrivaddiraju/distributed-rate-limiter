from __future__ import annotations

import asyncio
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageFont

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
DOCS_DIR = ROOT_DIR / "docs"
DOCS_DIR.mkdir(parents=True, exist_ok=True)


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _load_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    candidates = [
        "C:/Windows/Fonts/consolab.ttf" if bold else "C:/Windows/Fonts/consola.ttf",
        "C:/Windows/Fonts/seguisb.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _render_frame(snapshot: dict, step_label: str) -> Image.Image:
    w, h = 1120, 660
    img = Image.new("RGB", (w, h), (9, 13, 22))
    draw = ImageDraw.Draw(img)

    f_title = _load_font(22, bold=True)
    f_sub = _load_font(13)
    f_card_lbl = _load_font(12, bold=True)
    f_card_val = _load_font(26, bold=True)
    f_mono = _load_font(13)
    f_mono_b = _load_font(13, bold=True)

    # Header bar
    draw.rectangle([0, 0, w, 64], fill=(15, 23, 42))
    draw.line([0, 64, w, 64], fill=(30, 41, 59), width=1)
    draw.text((28, 14), "GATEKEEPER // Distributed API Rate Limiter", fill=(241, 245, 249), font=f_title)
    draw.text((28, 42), "Redis Lua (Token Bucket + Sliding Window) | FastAPI | PostgreSQL", fill=(148, 163, 184), font=f_sub)
    draw.rounded_rectangle([w - 310, 16, w - 24, 48], radius=8, fill=(30, 41, 59), outline=(99, 102, 241))
    draw.text((w - 296, 24), step_label, fill=(165, 180, 252), font=f_mono_b)

    y_cursor = 80
    ov = snapshot["overview"]
    alerts = snapshot["alerts"]

    # Breach Alert Banner (pops in dynamically when alert fires)
    if alerts:
        al = alerts[0]
        draw.rounded_rectangle([24, y_cursor, w - 24, y_cursor + 52], radius=10, fill=(76, 5, 25), outline=(244, 63, 94), width=2)
        draw.text((42, y_cursor + 10), f"[!] BREACH ALERT: {al['tenant_name']}", fill=(254, 205, 211), font=f_mono_b)
        draw.text((42, y_cursor + 30), al["message"][:115], fill=(253, 164, 175), font=f_sub)
        y_cursor += 66

    # KPI Cards
    cards = [
        ("TOTAL REQUESTS", f"{ov['total_requests']:,}", (129, 140, 248)),
        ("ALLOWED (200)", f"{ov['allowed_requests']:,}", (52, 211, 153)),
        ("BLOCKED (429)", f"{ov['blocked_requests']:,}", (251, 113, 133)),
        ("BLOCK RATE", f"{ov['block_rate_pct']}%", (251, 191, 36)),
        ("P95 OVERHEAD", f"{ov['p95_overhead_ms']} ms", (34, 211, 238)),
    ]
    card_w = (w - 48 - 4 * 14) // 5
    for idx, (lbl, val, color) in enumerate(cards):
        x0 = 24 + idx * (card_w + 14)
        x1 = x0 + card_w
        draw.rounded_rectangle([x0, y_cursor, x1, y_cursor + 86], radius=10, fill=(17, 24, 39), outline=(31, 41, 55))
        draw.text((x0 + 14, y_cursor + 14), lbl, fill=(148, 163, 184), font=f_card_lbl)
        draw.text((x0 + 14, y_cursor + 40), val, fill=color, font=f_card_val)

    y_cursor += 104

    # Left: Live Traffic Bar/Timeline Chart
    chart_x0, chart_y0, chart_x1, chart_y1 = 24, y_cursor, 700, h - 24
    draw.rounded_rectangle([chart_x0, chart_y0, chart_x1, chart_y1], radius=10, fill=(17, 24, 39), outline=(31, 41, 55))
    draw.text((chart_x0 + 16, chart_y0 + 14), "Live Traffic Enforcement History (Allowed vs HTTP 429 Blocked)", fill=(241, 245, 249), font=f_mono_b)

    history = snapshot["history"]
    plot_x0, plot_y0 = chart_x0 + 24, chart_y0 + 52
    plot_x1, plot_y1 = chart_x1 - 24, chart_y1 - 40
    draw.line([plot_x0, plot_y1, plot_x1, plot_y1], fill=(51, 65, 85), width=1)

    max_val = max([pt["allowed"] + pt["blocked"] for pt in history] + [50])
    total_slots = 7
    bar_slot = (plot_x1 - plot_x0) / total_slots
    for i, pt in enumerate(history):
        bx0 = int(plot_x0 + i * bar_slot + 10)
        bx1 = int(plot_x0 + (i + 1) * bar_slot - 10)
        if bx1 <= bx0:
            bx1 = bx0 + 8
        total_h = plot_y1 - plot_y0
        a_h = int((pt["allowed"] / max_val) * total_h)
        b_h = int((pt["blocked"] / max_val) * total_h)
        if a_h > 0:
            draw.rectangle([bx0, plot_y1 - a_h, bx1, plot_y1], fill=(16, 185, 129))
        if b_h > 0:
            draw.rectangle([bx0, plot_y1 - a_h - b_h, bx1, plot_y1 - a_h], fill=(244, 63, 94))
        draw.text((bx0 + 4, plot_y1 + 8), pt["label"], fill=(148, 163, 184), font=f_sub)

    # Legend
    draw.rectangle([chart_x0 + 24, chart_y0 + 36, chart_x0 + 36, chart_y0 + 46], fill=(16, 185, 129))
    draw.text((chart_x0 + 42, chart_y0 + 33), "Allowed (200)", fill=(148, 163, 184), font=f_sub)
    draw.rectangle([chart_x0 + 150, chart_y0 + 36, chart_x0 + 162, chart_y0 + 46], fill=(244, 63, 94))
    draw.text((chart_x0 + 168, chart_y0 + 33), "Blocked (429)", fill=(148, 163, 184), font=f_sub)

    # Right: Top Offenders & Tenant Breakdown
    right_x0, right_y0, right_x1, right_y1 = 716, y_cursor, w - 24, h - 24
    draw.rounded_rectangle([right_x0, right_y0, right_x1, right_y1], radius=10, fill=(17, 24, 39), outline=(31, 41, 55))
    draw.text((right_x0 + 16, right_y0 + 14), "Per-Tenant Enforcement", fill=(241, 245, 249), font=f_mono_b)

    ty = right_y0 + 50
    for row in snapshot["tenants"][:5]:
        draw.rounded_rectangle([right_x0 + 14, ty, right_x1 - 14, ty + 48], radius=8, fill=(15, 23, 42), outline=(30, 41, 59))
        draw.text((right_x0 + 24, ty + 7), f"{row['tenant_name']} ({row['primary_algorithm']})", fill=(226, 232, 240), font=f_mono_b)
        draw.text(
            (right_x0 + 24, ty + 27),
            f"200 OK: {row['allowed']}   |   429 Blocked: {row['blocked']} ({row['block_rate_pct']}%)",
            fill=(148, 163, 184) if row["blocked"] == 0 else (253, 164, 175),
            font=f_sub,
        )
        ty += 58

    return img


async def generate_demo() -> None:
    port = _find_free_port()
    db_file = ROOT_DIR / "loadtest" / f"demo_gif_{port}.db"
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    env["SYNC_DATABASE_URL"] = f"sqlite:///{db_file.as_posix()}"
    env["USE_FAKE_REDIS"] = "true"
    env["SEED_DEMO_DATA"] = "true"

    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
        cwd=str(BACKEND_DIR),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    url = f"http://127.0.0.1:{port}"
    frames: list[Image.Image] = []
    history: list[dict] = []

    try:
        async with httpx.AsyncClient(base_url=url, timeout=10.0) as client:
            for _ in range(40):
                try:
                    if (await client.get("/health")).status_code == 200:
                        break
                except Exception:
                    await asyncio.sleep(0.15)

            # Warm L1/L2 caches and reset metrics so telemetry starts warm
            for k in ("gk_demo_ent_10krpm", "gk_demo_pro_1000rpm"):
                await client.get("/api/v1/gateway/ping", headers={"X-API-Key": k})
            await client.post("/api/v1/metrics/reset")

            stages = [
                ("Stage 1: Steady Enterprise", [("gk_demo_ent_10krpm", 45)]),
                ("Stage 2: Steady + Pro Burst", [("gk_demo_ent_10krpm", 40), ("gk_demo_pro_1000rpm", 60)]),
                ("Stage 3: Pro Hits Burst Cap", [("gk_demo_ent_10krpm", 35), ("gk_demo_pro_1000rpm", 80)]),
                ("Stage 4: Bot Flood Starts", [("gk_demo_ent_10krpm", 35), ("gk_demo_abuse_strict", 40)]),
                ("Stage 5: Sustained Bot Attack", [("gk_demo_ent_10krpm", 35), ("gk_demo_abuse_strict", 80)]),
                ("Stage 6: Breach Alert Triggered", [("gk_demo_ent_10krpm", 30), ("gk_demo_abuse_strict", 90)]),
                ("Stage 7: Alert Active + Recovery", [("gk_demo_ent_10krpm", 50), ("gk_demo_pro_1000rpm", 20)]),
            ]

            for idx, (label, calls) in enumerate(stages, start=1):
                stage_allowed = 0
                stage_blocked = 0
                for key, cnt in calls:
                    res = (await client.post("/api/v1/metrics/simulate", json={"api_key": key, "count": cnt})).json()
                    stage_allowed += res["allowed"]
                    stage_blocked += res["blocked"]

                await asyncio.sleep(0.15)
                history.append({"label": f"T+{idx * 2}s", "allowed": stage_allowed, "blocked": stage_blocked})

                ov = (await client.get("/api/v1/metrics/overview")).json()
                tenants = (await client.get("/api/v1/metrics/tenants")).json()
                alerts = (await client.get("/api/v1/alerts/events?status=active")).json()

                frame = _render_frame(
                    {"overview": ov, "tenants": tenants, "alerts": alerts, "history": list(history)},
                    label,
                )
                frames.append(frame)

        out_gif = DOCS_DIR / "demo.gif"
        frames[0].save(
            out_gif,
            save_all=True,
            append_images=frames[1:],
            duration=1100,
            loop=0,
            optimize=True,
        )
        print(f"Generated live telemetry demo GIF: {out_gif} ({len(frames)} frames)")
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


if __name__ == "__main__":
    asyncio.run(generate_demo())
