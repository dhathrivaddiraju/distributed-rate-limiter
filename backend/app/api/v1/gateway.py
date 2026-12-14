from __future__ import annotations

import time
from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()


class InferenceRequest(BaseModel):
    prompt: str = "Summarize telemetry"
    max_tokens: int = 128


@router.get("/ping")
async def gateway_ping() -> dict:
    return {"ok": True, "service": "protected-gateway", "ts": time.time()}


@router.get("/data")
async def gateway_data() -> dict:
    return {
        "items": [
            {"id": "ord_101", "status": "fulfilled", "amount_usd": 49.0},
            {"id": "ord_102", "status": "processing", "amount_usd": 129.5},
        ]
    }


@router.post("/infer")
async def gateway_infer(payload: InferenceRequest) -> dict:
    return {
        "model": "gatekeeper-mock-llm",
        "prompt_chars": len(payload.prompt),
        "tokens_used": min(payload.max_tokens, 64),
        "output": f"Processed: {payload.prompt[:40]}",
    }


@router.post("/orders")
async def gateway_orders() -> dict:
    return {"created": True, "order_id": f"ord_{int(time.time() * 1000)}"}
