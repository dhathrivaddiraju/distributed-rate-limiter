from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.alert import AlertEvent, AlertRule
from app.schemas.alert import AlertEventOut, AlertRuleCreate, AlertRuleOut, AlertRuleUpdate

router = APIRouter()


@router.get("/rules", response_model=list[AlertRuleOut])
async def list_alert_rules(db: AsyncSession = Depends(get_db)) -> list[AlertRule]:
    stmt = select(AlertRule).order_by(AlertRule.created_at.desc())
    return list((await db.execute(stmt)).scalars().all())


@router.post("/rules", response_model=AlertRuleOut, status_code=status.HTTP_201_CREATED)
async def create_alert_rule(
    payload: AlertRuleCreate,
    db: AsyncSession = Depends(get_db),
) -> AlertRule:
    rule = AlertRule(**payload.model_dump())
    db.add(rule)
    await db.commit()
    await db.refresh(rule)
    return rule


@router.patch("/rules/{rule_id}", response_model=AlertRuleOut)
async def update_alert_rule(
    rule_id: str,
    payload: AlertRuleUpdate,
    db: AsyncSession = Depends(get_db),
) -> AlertRule:
    rule = (
        await db.execute(select(AlertRule).where(AlertRule.id == rule_id))
    ).scalar_one_or_none()
    if rule is None:
        raise HTTPException(status_code=404, detail="Alert rule not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(rule, k, v)
    await db.commit()
    await db.refresh(rule)
    return rule


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_alert_rule(rule_id: str, db: AsyncSession = Depends(get_db)) -> None:
    rule = (
        await db.execute(select(AlertRule).where(AlertRule.id == rule_id))
    ).scalar_one_or_none()
    if rule is None:
        raise HTTPException(status_code=404, detail="Alert rule not found.")
    await db.delete(rule)
    await db.commit()


@router.get("/events", response_model=list[AlertEventOut])
async def list_alert_events(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> list[AlertEvent]:
    stmt = select(AlertEvent).order_by(AlertEvent.triggered_at.desc()).limit(limit)
    if status_filter:
        stmt = stmt.where(AlertEvent.status == status_filter)
    return list((await db.execute(stmt)).scalars().all())


@router.post("/events/{alert_id}/acknowledge", response_model=AlertEventOut)
async def acknowledge_alert(alert_id: str, db: AsyncSession = Depends(get_db)) -> AlertEvent:
    alert = (
        await db.execute(select(AlertEvent).where(AlertEvent.id == alert_id))
    ).scalar_one_or_none()
    if alert is None:
        raise HTTPException(status_code=404, detail="Alert event not found.")
    alert.status = "acknowledged"
    alert.acknowledged_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(alert)
    return alert


@router.post("/events/{alert_id}/resolve", response_model=AlertEventOut)
async def resolve_alert(alert_id: str, db: AsyncSession = Depends(get_db)) -> AlertEvent:
    alert = (
        await db.execute(select(AlertEvent).where(AlertEvent.id == alert_id))
    ).scalar_one_or_none()
    if alert is None:
        raise HTTPException(status_code=404, detail="Alert event not found.")
    alert.status = "resolved"
    if alert.acknowledged_at is None:
        alert.acknowledged_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(alert)
    return alert
