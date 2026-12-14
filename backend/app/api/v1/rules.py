from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.rule import RateLimitRule
from app.models.tenant import Tenant
from app.schemas.rule import RateLimitRuleCreate, RateLimitRuleOut, RateLimitRuleUpdate

router = APIRouter()


@router.get("", response_model=list[RateLimitRuleOut])
async def list_rules(
    tenant_id: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> list[RateLimitRule]:
    stmt = select(RateLimitRule).order_by(RateLimitRule.created_at.desc())
    if tenant_id:
        stmt = stmt.where(RateLimitRule.tenant_id == tenant_id)
    return list((await db.execute(stmt)).scalars().all())


@router.post("", response_model=RateLimitRuleOut, status_code=status.HTTP_201_CREATED)
async def create_rule(
    payload: RateLimitRuleCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> RateLimitRule:
    tenant = (
        await db.execute(select(Tenant).where(Tenant.id == payload.tenant_id))
    ).scalar_one_or_none()
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found.")

    dup = (
        await db.execute(
            select(RateLimitRule).where(
                RateLimitRule.tenant_id == payload.tenant_id,
                RateLimitRule.endpoint_pattern == payload.endpoint_pattern,
            )
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise HTTPException(
            status_code=409,
            detail=f"Rule for endpoint '{payload.endpoint_pattern}' already exists for this tenant.",
        )

    rule = RateLimitRule(
        tenant_id=payload.tenant_id,
        endpoint_pattern=payload.endpoint_pattern,
        algorithm=payload.algorithm,
        limit=payload.limit,
        window_seconds=payload.window_seconds,
        burst_capacity=payload.burst_capacity or payload.limit,
        refill_rate=payload.refill_rate or round(payload.limit / payload.window_seconds, 6),
        failure_mode=payload.failure_mode,
        is_enabled=payload.is_enabled,
    )
    db.add(rule)
    await db.commit()
    await db.refresh(rule)
    await request.app.state.rule_cache.invalidate_api_key(tenant.api_key)
    return rule


@router.patch("/{rule_id}", response_model=RateLimitRuleOut)
async def update_rule(
    rule_id: str,
    payload: RateLimitRuleUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> RateLimitRule:
    rule = (
        await db.execute(select(RateLimitRule).where(RateLimitRule.id == rule_id))
    ).scalar_one_or_none()
    if rule is None:
        raise HTTPException(status_code=404, detail="Rule not found.")

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(rule, field, value)

    await db.commit()
    await db.refresh(rule)

    tenant = (
        await db.execute(select(Tenant).where(Tenant.id == rule.tenant_id))
    ).scalar_one_or_none()
    if tenant is not None:
        await request.app.state.rule_cache.invalidate_api_key(tenant.api_key)
    return rule


@router.delete("/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_rule(
    rule_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> None:
    rule = (
        await db.execute(select(RateLimitRule).where(RateLimitRule.id == rule_id))
    ).scalar_one_or_none()
    if rule is None:
        raise HTTPException(status_code=404, detail="Rule not found.")

    tenant = (
        await db.execute(select(Tenant).where(Tenant.id == rule.tenant_id))
    ).scalar_one_or_none()
    await db.delete(rule)
    await db.commit()
    if tenant is not None:
        await request.app.state.rule_cache.invalidate_api_key(tenant.api_key)
