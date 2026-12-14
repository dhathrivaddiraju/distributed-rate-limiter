from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.models.tenant import Tenant, generate_api_key
from app.schemas.tenant import TenantCreate, TenantOut, TenantUpdate

router = APIRouter()


@router.get("", response_model=list[TenantOut])
async def list_tenants(db: AsyncSession = Depends(get_db)) -> list[Tenant]:
    stmt = select(Tenant).options(selectinload(Tenant.rules)).order_by(Tenant.created_at.desc())
    result = await db.execute(stmt)
    return list(result.scalars().all())


@router.post("", response_model=TenantOut, status_code=status.HTTP_201_CREATED)
async def create_tenant(
    payload: TenantCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Tenant:
    existing = await db.execute(select(Tenant).where(Tenant.name == payload.name))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail=f"Tenant '{payload.name}' already exists.")

    api_key = payload.api_key or generate_api_key(f"gk_{payload.tier}")
    key_conflict = await db.execute(select(Tenant).where(Tenant.api_key == api_key))
    if key_conflict.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="API key is already assigned to another tenant.")

    tenant = Tenant(
        name=payload.name,
        api_key=api_key,
        tier=payload.tier,
        is_active=payload.is_active,
    )
    db.add(tenant)
    await db.commit()
    await db.refresh(tenant)
    await request.app.state.rule_cache.invalidate_api_key(tenant.api_key)
    return tenant


@router.get("/{tenant_id}", response_model=TenantOut)
async def get_tenant(tenant_id: str, db: AsyncSession = Depends(get_db)) -> Tenant:
    stmt = select(Tenant).options(selectinload(Tenant.rules)).where(Tenant.id == tenant_id)
    tenant = (await db.execute(stmt)).scalar_one_or_none()
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found.")
    return tenant


@router.patch("/{tenant_id}", response_model=TenantOut)
async def update_tenant(
    tenant_id: str,
    payload: TenantUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Tenant:
    stmt = select(Tenant).options(selectinload(Tenant.rules)).where(Tenant.id == tenant_id)
    tenant = (await db.execute(stmt)).scalar_one_or_none()
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found.")

    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(tenant, field, value)

    await db.commit()
    await db.refresh(tenant)
    await request.app.state.rule_cache.invalidate_api_key(tenant.api_key)
    return tenant


@router.post("/{tenant_id}/rotate-key", response_model=TenantOut)
async def rotate_tenant_key(
    tenant_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Tenant:
    stmt = select(Tenant).options(selectinload(Tenant.rules)).where(Tenant.id == tenant_id)
    tenant = (await db.execute(stmt)).scalar_one_or_none()
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found.")

    old_key = tenant.api_key
    tenant.api_key = generate_api_key(f"gk_{tenant.tier}")
    await db.commit()
    await db.refresh(tenant)
    await request.app.state.rule_cache.invalidate_api_key(old_key)
    await request.app.state.rule_cache.invalidate_api_key(tenant.api_key)
    return tenant


@router.delete("/{tenant_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_tenant(
    tenant_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> None:
    tenant = (await db.execute(select(Tenant).where(Tenant.id == tenant_id))).scalar_one_or_none()
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found.")

    api_key = tenant.api_key
    await db.delete(tenant)
    await db.commit()
    await request.app.state.rule_cache.invalidate_api_key(api_key)
