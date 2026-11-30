from __future__ import annotations

import uuid

from fastapi import APIRouter, Response

from app.schemas.financial_plan.plan_item import (
    ImportTrackingSetIn,
    ImportTrackingSetOut,
    PlanItemInput,
    PlanItemOut,
    RefreshOut,
)
from app.services.financial_plan import item_service

from .deps import DB, UserId

router = APIRouter(prefix="/plans/{plan_id}/items", tags=["Financial Plan - Assets & Liabilities"])


@router.get("", response_model=list[PlanItemOut])
async def list_items(plan_id: uuid.UUID, user_id: UserId, db: DB) -> list[PlanItemOut]:
    return await item_service.list_items(db, user_id, plan_id)


@router.post("", response_model=PlanItemOut, status_code=201)
async def create_item(plan_id: uuid.UUID, body: PlanItemInput, user_id: UserId, db: DB) -> PlanItemOut:
    return await item_service.create_item(db, user_id, plan_id, body)


@router.post("/import-tracking-set", response_model=ImportTrackingSetOut)
async def import_tracking_set(
    plan_id: uuid.UUID, body: ImportTrackingSetIn, user_id: UserId, db: DB
) -> ImportTrackingSetOut:
    created, skipped, items = await item_service.import_tracking_set(db, user_id, plan_id, body)
    return ImportTrackingSetOut(created=created, skipped=skipped, items=items)


@router.post("/refresh", response_model=RefreshOut)
async def refresh_items(plan_id: uuid.UUID, user_id: UserId, db: DB) -> RefreshOut:
    return RefreshOut(updated=await item_service.refresh_items(db, user_id, plan_id))


@router.put("/{item_id}", response_model=PlanItemOut)
async def update_item(
    plan_id: uuid.UUID, item_id: uuid.UUID, body: PlanItemInput, user_id: UserId, db: DB
) -> PlanItemOut:
    return await item_service.update_item(db, user_id, plan_id, item_id, body)


@router.delete("/{item_id}", status_code=204, response_model=None)
async def delete_item(plan_id: uuid.UUID, item_id: uuid.UUID, user_id: UserId, db: DB) -> Response:
    await item_service.delete_item(db, user_id, plan_id, item_id)
    return Response(status_code=204)


@router.post("/{item_id}/freeze", response_model=PlanItemOut)
async def freeze_item(plan_id: uuid.UUID, item_id: uuid.UUID, user_id: UserId, db: DB) -> PlanItemOut:
    return await item_service.freeze_item(db, user_id, plan_id, item_id)


@router.post("/{item_id}/unfreeze", response_model=PlanItemOut)
async def unfreeze_item(plan_id: uuid.UUID, item_id: uuid.UUID, user_id: UserId, db: DB) -> PlanItemOut:
    return await item_service.unfreeze_item(db, user_id, plan_id, item_id)
