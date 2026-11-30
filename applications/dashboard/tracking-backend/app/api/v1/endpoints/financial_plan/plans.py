from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response

from app.schemas.financial_plan.plan import (
    CopyPlanIn,
    PlanDetail,
    PlanInput,
    PlanList,
    PlanSummary,
    PlanUpdate,
    TypeRuleOut,
    TypeRulesPut,
)
from app.services.financial_plan import plan_service

from .deps import DB, UserId

router = APIRouter(prefix="/plans", tags=["Financial Plan - Plans"])


@router.get("", response_model=PlanList)
async def list_plans(
    user_id: UserId,
    db: DB,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PlanList:
    rows, total = await plan_service.list_plans(db, user_id, limit=limit, offset=offset)
    return PlanList(
        items=[PlanSummary.model_validate(r) for r in rows], total=total, limit=limit, offset=offset
    )


@router.post("", response_model=PlanDetail, status_code=201)
async def create_plan(body: PlanInput, user_id: UserId, db: DB) -> PlanDetail:
    return await plan_service.create_plan(db, user_id, body)


@router.get("/{plan_id}", response_model=PlanDetail)
async def get_plan(plan_id: uuid.UUID, user_id: UserId, db: DB) -> PlanDetail:
    return await plan_service.get_plan_detail(db, user_id, plan_id)


@router.put("/{plan_id}", response_model=PlanDetail)
async def update_plan(plan_id: uuid.UUID, body: PlanUpdate, user_id: UserId, db: DB) -> PlanDetail:
    return await plan_service.update_plan(db, user_id, plan_id, body)


@router.delete("/{plan_id}", status_code=204, response_model=None)
async def delete_plan(plan_id: uuid.UUID, user_id: UserId, db: DB) -> Response:
    await plan_service.delete_plan(db, user_id, plan_id)
    return Response(status_code=204)


@router.post("/{plan_id}/copy", response_model=PlanDetail, status_code=201)
async def copy_plan(plan_id: uuid.UUID, user_id: UserId, db: DB, body: CopyPlanIn | None = None) -> PlanDetail:
    return await plan_service.copy_plan(db, user_id, plan_id, body or CopyPlanIn())


@router.get("/{plan_id}/type-rules", response_model=list[TypeRuleOut])
async def get_type_rules(plan_id: uuid.UUID, user_id: UserId, db: DB) -> list[TypeRuleOut]:
    return await plan_service.list_type_rules(db, user_id, plan_id)


@router.put("/{plan_id}/type-rules", response_model=list[TypeRuleOut])
async def put_type_rules(plan_id: uuid.UUID, body: TypeRulesPut, user_id: UserId, db: DB) -> list[TypeRuleOut]:
    return await plan_service.put_type_rules(db, user_id, plan_id, body.rules)
