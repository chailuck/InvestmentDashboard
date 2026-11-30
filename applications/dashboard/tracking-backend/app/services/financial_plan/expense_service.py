"""Future-expense library (templates) and plan-owned expense snapshots.

Design rules (sections 2.3 / 2.8):
  * a template edit NEVER changes a plan snapshot;
  * a template delete NEVER touches plans (FK ``ON DELETE SET NULL``);
  * copying a template into a plan creates a snapshot (one per template per
    plan -> a second copy is 409); re-sync overwrites the snapshot from the
    template only on an explicit confirmed call;
  * copy-from-plan inserts copies (``source_expense_id`` preserved) and skips
    duplicates by ``source_expense_id``.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.models.fp_base import EXPENSE_CONTENT_FIELDS
from app.models.fp_expense_template import FpExpenseTemplate
from app.models.fp_plan import FpPlan
from app.models.fp_plan_expense import FpPlanExpense
from app.schemas.financial_plan.expense import ExpenseInput, PlanExpenseInput

from .common import commit_or_conflict, count_where
from .errors import bad_request, conflict, not_found
from .ownership import get_plan_expense_or_404, get_plan_or_404, get_template_or_404

_log = get_logger("fp.expenses")


def _content(data: ExpenseInput) -> dict:
    return {f: getattr(data, f) for f in EXPENSE_CONTENT_FIELDS}


def _template_content(tpl: FpExpenseTemplate) -> dict:
    return {f: getattr(tpl, f) for f in EXPENSE_CONTENT_FIELDS}


# ── templates (library) ─────────────────────────────────────────────────────


async def list_templates(
    db: AsyncSession, user_id: uuid.UUID, *, limit: int, offset: int, q: str | None
) -> tuple[list[FpExpenseTemplate], int]:
    conditions = [FpExpenseTemplate.user_id == user_id]
    if q:
        conditions.append(func.lower(FpExpenseTemplate.name).contains(q.strip().lower(), autoescape=True))
    total = await count_where(db, FpExpenseTemplate, *conditions)
    rows = (
        await db.execute(
            select(FpExpenseTemplate)
            .where(*conditions)
            .order_by(FpExpenseTemplate.name.asc(), FpExpenseTemplate.id.asc())
            .limit(limit)
            .offset(offset)
        )
    ).scalars().all()
    return list(rows), total


async def _template_name_taken(
    db: AsyncSession, user_id: uuid.UUID, name: str, exclude_id: uuid.UUID | None = None
) -> bool:
    stmt = select(FpExpenseTemplate.id).where(FpExpenseTemplate.user_id == user_id, FpExpenseTemplate.name == name)
    if exclude_id is not None:
        stmt = stmt.where(FpExpenseTemplate.id != exclude_id)
    return (await db.execute(stmt.limit(1))).first() is not None


async def create_template(db: AsyncSession, user_id: uuid.UUID, data: ExpenseInput) -> FpExpenseTemplate:
    if await count_where(db, FpExpenseTemplate, FpExpenseTemplate.user_id == user_id) >= get_settings().fp_max_templates:
        raise conflict("Expense template limit reached")
    if await _template_name_taken(db, user_id, data.name):
        raise conflict("An expense template with this name already exists")
    tpl = FpExpenseTemplate(user_id=user_id, **_content(data))
    db.add(tpl)
    await commit_or_conflict(db, "An expense template with this name already exists")
    await db.refresh(tpl)
    _log.info("fp template created", template_id=str(tpl.id))
    return tpl


async def get_template(db: AsyncSession, user_id: uuid.UUID, template_id: uuid.UUID) -> FpExpenseTemplate:
    return await get_template_or_404(db, template_id, user_id)


async def update_template(
    db: AsyncSession, user_id: uuid.UUID, template_id: uuid.UUID, data: ExpenseInput
) -> FpExpenseTemplate:
    tpl = await get_template_or_404(db, template_id, user_id)
    if await _template_name_taken(db, user_id, data.name, exclude_id=tpl.id):
        raise conflict("An expense template with this name already exists")
    for field, value in _content(data).items():
        setattr(tpl, field, value)
    await commit_or_conflict(db, "An expense template with this name already exists")
    await db.refresh(tpl)
    _log.info("fp template updated", template_id=str(tpl.id))
    return tpl


async def delete_template(db: AsyncSession, user_id: uuid.UUID, template_id: uuid.UUID) -> None:
    tpl = await get_template_or_404(db, template_id, user_id)
    await db.delete(tpl)
    await db.commit()
    _log.info("fp template deleted", template_id=str(template_id))


# ── plan expenses (snapshots) ───────────────────────────────────────────────


def is_out_of_sync(expense: FpPlanExpense, template_updated_at: datetime | None) -> bool:
    """A snapshot is out of sync when its template changed after the last sync."""
    if expense.source_expense_id is None or template_updated_at is None or expense.synced_at is None:
        return False
    return template_updated_at > expense.synced_at


async def _template_updated_map(db: AsyncSession, user_id: uuid.UUID, ids: set[uuid.UUID]) -> dict[uuid.UUID, datetime]:
    if not ids:
        return {}
    rows = await db.execute(
        select(FpExpenseTemplate.id, FpExpenseTemplate.updated_at).where(
            FpExpenseTemplate.id.in_(ids), FpExpenseTemplate.user_id == user_id
        )
    )
    return {r.id: r.updated_at for r in rows}


async def list_plan_expenses(
    db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID
) -> list[tuple[FpPlanExpense, bool]]:
    plan = await get_plan_or_404(db, plan_id, user_id)
    rows = list(
        (
            await db.execute(
                select(FpPlanExpense)
                .where(FpPlanExpense.plan_id == plan.id, FpPlanExpense.user_id == user_id)
                .order_by(FpPlanExpense.start_year.asc(), FpPlanExpense.created_at.asc(), FpPlanExpense.id.asc())
            )
        ).scalars()
    )
    tpl_updated = await _template_updated_map(db, user_id, {r.source_expense_id for r in rows if r.source_expense_id})
    return [(r, is_out_of_sync(r, tpl_updated.get(r.source_expense_id))) for r in rows]


async def _check_expense_cap(db: AsyncSession, plan: FpPlan, adding: int = 1) -> None:
    current = await count_where(db, FpPlanExpense, FpPlanExpense.plan_id == plan.id)
    if current + adding > get_settings().fp_max_expenses_per_plan:
        raise conflict("Plan expense limit reached")


async def create_plan_expense(
    db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID, data: PlanExpenseInput
) -> FpPlanExpense:
    # Row lock serialises concurrent creates so the cap check cannot be raced.
    plan = await get_plan_or_404(db, plan_id, user_id, for_update=True)
    await _check_expense_cap(db, plan)
    expense = FpPlanExpense(user_id=user_id, plan_id=plan.id, enabled=data.enabled, **_content(data))
    db.add(expense)
    await commit_or_conflict(db, "Plan expense conflicts with an existing one")
    await db.refresh(expense)
    _log.info("fp plan expense created", plan_id=str(plan.id), expense_id=str(expense.id))
    return expense


async def update_plan_expense(
    db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID, expense_id: uuid.UUID, data: PlanExpenseInput
) -> FpPlanExpense:
    plan = await get_plan_or_404(db, plan_id, user_id)
    expense = await get_plan_expense_or_404(db, expense_id, plan)
    for field, value in _content(data).items():
        setattr(expense, field, value)
    expense.enabled = data.enabled
    await commit_or_conflict(db, "Plan expense conflicts with an existing one")
    await db.refresh(expense)
    _log.info("fp plan expense updated", plan_id=str(plan.id), expense_id=str(expense.id))
    return expense


async def delete_plan_expense(
    db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID, expense_id: uuid.UUID
) -> None:
    plan = await get_plan_or_404(db, plan_id, user_id)
    expense = await get_plan_expense_or_404(db, expense_id, plan)
    await db.execute(delete(FpPlanExpense).where(FpPlanExpense.id == expense.id, FpPlanExpense.plan_id == plan.id))
    await db.commit()
    _log.info("fp plan expense deleted", plan_id=str(plan.id), expense_id=str(expense_id))


async def add_from_template(
    db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID, template_id: uuid.UUID
) -> FpPlanExpense:
    plan = await get_plan_or_404(db, plan_id, user_id, for_update=True)
    tpl = await get_template_or_404(db, template_id, user_id)
    existing = (
        await db.execute(
            select(FpPlanExpense.id).where(
                FpPlanExpense.plan_id == plan.id, FpPlanExpense.source_expense_id == tpl.id
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise conflict(f"This template is already snapshotted in this plan (planExpenseId={existing})")
    await _check_expense_cap(db, plan)
    expense = FpPlanExpense(
        user_id=user_id,
        plan_id=plan.id,
        source_expense_id=tpl.id,
        enabled=True,
        synced_at=datetime.now(timezone.utc),
        **_template_content(tpl),
    )
    db.add(expense)
    await commit_or_conflict(db, "This template is already snapshotted in this plan")
    await db.refresh(expense)
    _log.info("fp plan expense snapshotted", plan_id=str(plan.id), expense_id=str(expense.id))
    return expense


async def resync_from_template(
    db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID, expense_id: uuid.UUID
) -> FpPlanExpense:
    plan = await get_plan_or_404(db, plan_id, user_id)
    expense = await get_plan_expense_or_404(db, expense_id, plan)
    if expense.source_expense_id is None:
        raise bad_request("This expense has no source template to re-sync from")
    tpl = (
        await db.execute(
            select(FpExpenseTemplate).where(
                FpExpenseTemplate.id == expense.source_expense_id, FpExpenseTemplate.user_id == user_id
            )
        )
    ).scalar_one_or_none()
    if tpl is None:
        raise not_found("Source template (it no longer exists)")
    for field, value in _template_content(tpl).items():
        setattr(expense, field, value)
    expense.synced_at = datetime.now(timezone.utc)
    await commit_or_conflict(db, "Plan expense conflicts with an existing one")
    await db.refresh(expense)
    _log.info("fp plan expense resynced", plan_id=str(plan.id), expense_id=str(expense.id))
    return expense


async def copy_from_plan(
    db: AsyncSession,
    user_id: uuid.UUID,
    plan_id: uuid.UUID,
    source_plan_id: uuid.UUID,
    expense_ids: list[uuid.UUID] | None,
) -> tuple[int, int]:
    target = await get_plan_or_404(db, plan_id, user_id, for_update=True)
    source = await get_plan_or_404(db, source_plan_id, user_id)
    if source.id == target.id:
        raise bad_request("sourcePlanId must differ from the target plan")

    stmt = select(FpPlanExpense).where(FpPlanExpense.plan_id == source.id, FpPlanExpense.user_id == user_id)
    if expense_ids is not None:
        stmt = stmt.where(FpPlanExpense.id.in_(expense_ids))
        found = {r.id for r in (await db.execute(stmt)).scalars()}
        if found != set(expense_ids):
            raise not_found("Plan expense")
    source_rows = list((await db.execute(stmt.order_by(FpPlanExpense.created_at, FpPlanExpense.id))).scalars())

    have_sources = set(
        (
            await db.execute(
                select(FpPlanExpense.source_expense_id).where(
                    FpPlanExpense.plan_id == target.id, FpPlanExpense.source_expense_id.is_not(None)
                )
            )
        ).scalars()
    )
    to_copy: list[FpPlanExpense] = []
    skipped = 0
    for row in source_rows:
        if row.source_expense_id is not None and row.source_expense_id in have_sources:
            skipped += 1
            continue
        if row.source_expense_id is not None:
            have_sources.add(row.source_expense_id)
        to_copy.append(row)

    await _check_expense_cap(db, target, adding=len(to_copy))
    for row in to_copy:
        db.add(
            FpPlanExpense(
                user_id=user_id,
                plan_id=target.id,
                source_expense_id=row.source_expense_id,
                enabled=row.enabled,
                synced_at=row.synced_at,
                **_template_content(row),  # type: ignore[arg-type]
            )
        )
    await commit_or_conflict(db, "Plan expense conflicts with an existing one")
    _log.info("fp plan expenses copied", plan_id=str(target.id), created=len(to_copy), skipped=skipped)
    return len(to_copy), skipped
