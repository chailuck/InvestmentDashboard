from __future__ import annotations

import uuid

from fastapi import APIRouter, Response

from app.models.fp_plan_expense import FpPlanExpense
from app.schemas.financial_plan.expense import (
    CopyFromPlanIn,
    CopyFromPlanOut,
    FromTemplateIn,
    PlanExpenseInput,
    PlanExpenseOut,
    ResyncIn,
)
from app.services.financial_plan import expense_service

from .deps import DB, UserId

router = APIRouter(prefix="/plans/{plan_id}/expenses", tags=["Financial Plan - Plan Expenses"])


def _out(expense: FpPlanExpense, out_of_sync: bool = False) -> PlanExpenseOut:
    model = PlanExpenseOut.model_validate(expense)
    model.out_of_sync = out_of_sync
    return model


@router.get("", response_model=list[PlanExpenseOut])
async def list_expenses(plan_id: uuid.UUID, user_id: UserId, db: DB) -> list[PlanExpenseOut]:
    return [_out(e, stale) for e, stale in await expense_service.list_plan_expenses(db, user_id, plan_id)]


@router.post("", response_model=PlanExpenseOut, status_code=201)
async def create_expense(plan_id: uuid.UUID, body: PlanExpenseInput, user_id: UserId, db: DB) -> PlanExpenseOut:
    return _out(await expense_service.create_plan_expense(db, user_id, plan_id, body))


@router.post("/from-template", response_model=PlanExpenseOut, status_code=201)
async def from_template(plan_id: uuid.UUID, body: FromTemplateIn, user_id: UserId, db: DB) -> PlanExpenseOut:
    return _out(await expense_service.add_from_template(db, user_id, plan_id, body.template_id))


@router.post("/copy-from-plan", response_model=CopyFromPlanOut)
async def copy_from_plan(plan_id: uuid.UUID, body: CopyFromPlanIn, user_id: UserId, db: DB) -> CopyFromPlanOut:
    created, skipped = await expense_service.copy_from_plan(
        db, user_id, plan_id, body.source_plan_id, body.expense_ids
    )
    return CopyFromPlanOut(created=created, skipped=skipped)


@router.put("/{expense_id}", response_model=PlanExpenseOut)
async def update_expense(
    plan_id: uuid.UUID, expense_id: uuid.UUID, body: PlanExpenseInput, user_id: UserId, db: DB
) -> PlanExpenseOut:
    return _out(await expense_service.update_plan_expense(db, user_id, plan_id, expense_id, body))


@router.delete("/{expense_id}", status_code=204, response_model=None)
async def delete_expense(plan_id: uuid.UUID, expense_id: uuid.UUID, user_id: UserId, db: DB) -> Response:
    await expense_service.delete_plan_expense(db, user_id, plan_id, expense_id)
    return Response(status_code=204)


@router.post("/{expense_id}/resync", response_model=PlanExpenseOut)
async def resync_expense(
    plan_id: uuid.UUID, expense_id: uuid.UUID, body: ResyncIn, user_id: UserId, db: DB
) -> PlanExpenseOut:
    return _out(await expense_service.resync_from_template(db, user_id, plan_id, expense_id))
