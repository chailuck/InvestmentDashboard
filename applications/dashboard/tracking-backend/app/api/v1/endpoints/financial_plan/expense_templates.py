from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response

from app.models.fp_expense_template import FpExpenseTemplate
from app.schemas.financial_plan.expense import ExpenseInput, ExpenseTemplateList, ExpenseTemplateOut
from app.services.financial_plan import expense_service

from .deps import DB, UserId

router = APIRouter(prefix="/expense-templates", tags=["Financial Plan - Expense Library"])


@router.get("", response_model=ExpenseTemplateList)
async def list_templates(
    user_id: UserId,
    db: DB,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    q: Annotated[str | None, Query(max_length=255)] = None,
) -> ExpenseTemplateList:
    rows, total = await expense_service.list_templates(db, user_id, limit=limit, offset=offset, q=q)
    return ExpenseTemplateList(
        items=[ExpenseTemplateOut.model_validate(r) for r in rows], total=total, limit=limit, offset=offset
    )


@router.post("", response_model=ExpenseTemplateOut, status_code=201)
async def create_template(body: ExpenseInput, user_id: UserId, db: DB) -> FpExpenseTemplate:
    return await expense_service.create_template(db, user_id, body)


@router.get("/{template_id}", response_model=ExpenseTemplateOut)
async def get_template(template_id: uuid.UUID, user_id: UserId, db: DB) -> FpExpenseTemplate:
    return await expense_service.get_template(db, user_id, template_id)


@router.put("/{template_id}", response_model=ExpenseTemplateOut)
async def update_template(template_id: uuid.UUID, body: ExpenseInput, user_id: UserId, db: DB) -> FpExpenseTemplate:
    return await expense_service.update_template(db, user_id, template_id, body)


@router.delete("/{template_id}", status_code=204, response_model=None)
async def delete_template(template_id: uuid.UUID, user_id: UserId, db: DB) -> Response:
    await expense_service.delete_template(db, user_id, template_id)
    return Response(status_code=204)
