"""Ownership helpers - the ONLY place fp_* rows are fetched by id.

Rule (design section 8): every lookup filters by ``id AND user_id``; a child
resource also verifies its parent plan belongs to the caller first. No match
-> 404, never 403 and never a different message for "exists but not yours",
so existence is never revealed. No router queries a child by id alone.
"""

from __future__ import annotations

import uuid
from typing import TypeVar

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.fp_expense_template import FpExpenseTemplate
from app.models.fp_plan import FpPlan
from app.models.fp_plan_expense import FpPlanExpense
from app.models.fp_plan_income_stream import FpPlanIncomeStream
from app.models.fp_plan_item import FpPlanItem
from app.models.fp_scenario import FpScenario
from app.models.item_type import ItemType
from app.models.tracking_set import TrackingSet

from .errors import FpError, not_found

T = TypeVar("T")


def parse_user_id(user_id: str) -> uuid.UUID:
    try:
        return uuid.UUID(user_id)
    except (ValueError, AttributeError, TypeError) as exc:
        raise FpError(401, "Invalid authentication subject") from exc


async def get_plan_or_404(
    db: AsyncSession, plan_id: uuid.UUID, user_id: uuid.UUID, *, for_update: bool = False
) -> FpPlan:
    stmt = select(FpPlan).where(FpPlan.id == plan_id, FpPlan.user_id == user_id)
    if for_update:
        stmt = stmt.with_for_update()
    plan = (await db.execute(stmt)).scalar_one_or_none()
    if plan is None:
        raise not_found("Plan")
    return plan


async def lock_plan(db: AsyncSession, plan: FpPlan) -> None:
    """Take (or re-take) the ``FOR UPDATE`` row lock on ``plan`` until commit.

    Serialises check-then-insert quota checks on the plan's children.
    """
    await db.execute(select(FpPlan.id).where(FpPlan.id == plan.id).with_for_update())


async def _get_child(db: AsyncSession, model: type[T], child_id: uuid.UUID, plan: FpPlan, what: str) -> T:
    stmt = select(model).where(
        model.id == child_id,  # type: ignore[attr-defined]
        model.plan_id == plan.id,  # type: ignore[attr-defined]
        model.user_id == plan.user_id,  # type: ignore[attr-defined]
    )
    obj = (await db.execute(stmt)).scalar_one_or_none()
    if obj is None:
        raise not_found(what)
    return obj


async def get_item_or_404(db: AsyncSession, item_id: uuid.UUID, plan: FpPlan) -> FpPlanItem:
    return await _get_child(db, FpPlanItem, item_id, plan, "Plan item")


async def get_stream_or_404(db: AsyncSession, stream_id: uuid.UUID, plan: FpPlan) -> FpPlanIncomeStream:
    return await _get_child(db, FpPlanIncomeStream, stream_id, plan, "Income stream")


async def get_plan_expense_or_404(db: AsyncSession, expense_id: uuid.UUID, plan: FpPlan) -> FpPlanExpense:
    return await _get_child(db, FpPlanExpense, expense_id, plan, "Plan expense")


async def get_scenario_or_404(db: AsyncSession, scenario_id: uuid.UUID, plan: FpPlan) -> FpScenario:
    return await _get_child(db, FpScenario, scenario_id, plan, "Scenario")


async def get_template_or_404(db: AsyncSession, template_id: uuid.UUID, user_id: uuid.UUID) -> FpExpenseTemplate:
    stmt = select(FpExpenseTemplate).where(
        FpExpenseTemplate.id == template_id, FpExpenseTemplate.user_id == user_id
    )
    tpl = (await db.execute(stmt)).scalar_one_or_none()
    if tpl is None:
        raise not_found("Expense template")
    return tpl


async def get_tracking_set_or_404(db: AsyncSession, set_id: uuid.UUID, user_id: uuid.UUID) -> TrackingSet:
    obj = (
        await db.execute(select(TrackingSet).where(TrackingSet.id == set_id, TrackingSet.user_id == user_id))
    ).scalar_one_or_none()
    if obj is None:
        raise not_found("Tracking set")
    return obj


async def get_item_type_or_404(db: AsyncSession, item_type_id: uuid.UUID) -> ItemType:
    """Item types are global (not user-owned): only existence is checked."""
    obj = (await db.execute(select(ItemType).where(ItemType.id == item_type_id))).scalar_one_or_none()
    if obj is None:
        raise not_found("Item type")
    return obj
