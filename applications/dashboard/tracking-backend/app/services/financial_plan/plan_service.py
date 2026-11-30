"""Plan aggregate use cases: CRUD (optimistic concurrency), deep copy, type-rule
seeding / editing and the PlanDetail read model.

Plan isolation (design 9): nothing here ever touches another plan's rows - all
child queries are scoped by ``plan_id`` AND ``user_id``, and copy creates a
brand-new aggregate in a single transaction.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.models.fp_plan import FpPlan
from app.models.fp_plan_expense import FpPlanExpense
from app.models.fp_plan_income_stream import FpPlanIncomeStream
from app.models.fp_plan_item import FpPlanItem
from app.models.fp_plan_item_type_rule import FpPlanItemTypeRule
from app.models.fp_scenario import FpScenario
from app.schemas.financial_plan.plan import (
    CopyPlanIn,
    PlanCounts,
    PlanDetail,
    PlanInput,
    PlanUpdate,
    TypeRuleBrief,
    TypeRuleIn,
    TypeRuleOut,
)
from app.services.item_type_capabilities import Capability
from app.services.item_type_registry import ItemTypeRegistry

from .common import column_values, commit_or_conflict, count_where, flush_or_conflict
from .errors import bad_request, conflict, not_found
from .item_service import load_rules, refresh_live_cache
from .ownership import get_plan_or_404
from .scenario_service import remap_override_item_ids

_log = get_logger("fp.plans")

_PLAN_FIELDS = (
    "name",
    "description",
    "retirement_age",
    "lifespan_age",
    "inflation_rate",
    "default_return_rate",
    "current_living_expense_monthly",
    "retirement_expense_mode",
    "retirement_expense_ratio",
    "retirement_expense_amount_monthly",
    "target_monthly_income",
)


def effective_target_monthly_income(plan: FpPlan) -> Decimal:
    """Explicit target if set, else the retirement living expense (ratio *
    current, or the fixed amount). Today's money, per month."""
    if plan.target_monthly_income is not None:
        return plan.target_monthly_income
    if plan.retirement_expense_mode == "amount":
        return plan.retirement_expense_amount_monthly or Decimal(0)
    return plan.current_living_expense_monthly * plan.retirement_expense_ratio


def _check_business_rules(data: PlanInput) -> None:
    if data.retirement_expense_mode == "amount" and data.retirement_expense_amount_monthly is None:
        raise bad_request("retirementExpenseAmountMonthly is required when retirementExpenseMode is 'amount'")


async def _name_taken(db: AsyncSession, user_id: uuid.UUID, name: str, exclude: uuid.UUID | None = None) -> bool:
    stmt = select(FpPlan.id).where(FpPlan.user_id == user_id, FpPlan.name == name)
    if exclude is not None:
        stmt = stmt.where(FpPlan.id != exclude)
    return (await db.execute(stmt.limit(1))).first() is not None


# ── type rules ──────────────────────────────────────────────────────────────


async def seed_type_rules(db: AsyncSession, plan: FpPlan) -> None:
    """One row per non-archived item type; ``included = NOT counts_as_property``
    (capability-driven - a renamed Property type is still excluded)."""
    registry = await ItemTypeRegistry.create(db)
    for rt in registry.active_ordered():
        db.add(
            FpPlanItemTypeRule(
                plan_id=plan.id,
                item_type_id=rt.id,
                user_id=plan.user_id,
                included=not rt.has_capability(Capability.COUNTS_AS_PROPERTY.value),
            )
        )


async def list_type_rules(db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID) -> list[TypeRuleOut]:
    plan = await get_plan_or_404(db, plan_id, user_id)
    return await _type_rules_out(db, plan)


async def _type_rules_out(db: AsyncSession, plan: FpPlan) -> list[TypeRuleOut]:
    registry = await ItemTypeRegistry.create(db)
    rules = await load_rules(db, plan)
    return [
        TypeRuleOut(
            item_type_id=rt.id,
            label=rt.label,
            slug=rt.slug,
            counts_as_property=rt.has_capability(Capability.COUNTS_AS_PROPERTY.value),
            included=rules.get(rt.id, True),
        )
        for rt in registry.active_ordered()
    ]


async def put_type_rules(
    db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID, rules: list[TypeRuleIn]
) -> list[TypeRuleOut]:
    plan = await get_plan_or_404(db, plan_id, user_id)
    wanted = {r.item_type_id: r.included for r in rules}  # duplicates: last wins
    if wanted:
        registry = await ItemTypeRegistry.create(db)
        unknown = [t for t in wanted if t not in registry.by_id]
        if unknown:
            raise not_found("Item type")
        for type_id, included in wanted.items():
            stmt = pg_insert(FpPlanItemTypeRule).values(
                plan_id=plan.id, item_type_id=type_id, user_id=user_id, included=included
            )
            await db.execute(
                stmt.on_conflict_do_update(
                    index_elements=["plan_id", "item_type_id"], set_={"included": included}
                )
            )
    await db.commit()
    _log.info("fp type rules saved", plan_id=str(plan.id), count=len(wanted))
    return await _type_rules_out(db, plan)


# ── read models ─────────────────────────────────────────────────────────────


async def _counts(db: AsyncSession, plan: FpPlan) -> PlanCounts:
    async def n(model: type) -> int:
        return await count_where(db, model, model.plan_id == plan.id)  # type: ignore[attr-defined]

    return PlanCounts(
        items=await n(FpPlanItem),
        streams=await n(FpPlanIncomeStream),
        expenses=await n(FpPlanExpense),
        scenarios=await n(FpScenario),
    )


async def build_detail(db: AsyncSession, plan: FpPlan) -> PlanDetail:
    rules = await _type_rules_out(db, plan)
    return PlanDetail(
        id=plan.id,
        name=plan.name,
        description=plan.description,
        retirement_age=plan.retirement_age,
        lifespan_age=plan.lifespan_age,
        inflation_rate=plan.inflation_rate,
        default_return_rate=plan.default_return_rate,
        current_living_expense_monthly=plan.current_living_expense_monthly,
        retirement_expense_mode=plan.retirement_expense_mode,
        retirement_expense_ratio=plan.retirement_expense_ratio,
        retirement_expense_amount_monthly=plan.retirement_expense_amount_monthly,
        target_monthly_income=plan.target_monthly_income,
        row_version=plan.row_version,
        tracking_set_id=plan.tracking_set_id,
        effective_target_monthly_income=effective_target_monthly_income(plan),
        counts=await _counts(db, plan),
        type_rules=[TypeRuleBrief(item_type_id=r.item_type_id, label=r.label, included=r.included) for r in rules],
        created_at=plan.created_at,
        updated_at=plan.updated_at,
    )


async def list_plans(
    db: AsyncSession, user_id: uuid.UUID, *, limit: int, offset: int
) -> tuple[list[FpPlan], int]:
    total = await count_where(db, FpPlan, FpPlan.user_id == user_id)
    rows = (
        await db.execute(
            select(FpPlan)
            .where(FpPlan.user_id == user_id)
            .order_by(FpPlan.updated_at.desc(), FpPlan.id.asc())
            .limit(limit)
            .offset(offset)
        )
    ).scalars()
    return list(rows), total


async def get_plan_detail(db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID) -> PlanDetail:
    plan = await get_plan_or_404(db, plan_id, user_id)
    # Design 2.5: write-through of the live cache on plan-detail GET (single
    # UPDATE per changed row; skipped when nothing changed).
    await refresh_live_cache(db, plan)
    return await build_detail(db, plan)


# ── mutations ───────────────────────────────────────────────────────────────


async def create_plan(db: AsyncSession, user_id: uuid.UUID, data: PlanInput) -> PlanDetail:
    _check_business_rules(data)
    if await count_where(db, FpPlan, FpPlan.user_id == user_id) >= get_settings().fp_max_plans:
        raise conflict("Plan limit reached")
    if await _name_taken(db, user_id, data.name):
        raise conflict("A plan with this name already exists")
    plan = FpPlan(user_id=user_id, **{f: getattr(data, f) for f in _PLAN_FIELDS})
    db.add(plan)
    await flush_or_conflict(db, "A plan with this name already exists")
    await seed_type_rules(db, plan)
    await commit_or_conflict(db, "A plan with this name already exists")
    await db.refresh(plan)
    _log.info("fp plan created", plan_id=str(plan.id))
    return await build_detail(db, plan)


async def update_plan(db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID, data: PlanUpdate) -> PlanDetail:
    _check_business_rules(data)
    plan = await get_plan_or_404(db, plan_id, user_id, for_update=True)
    if plan.row_version != data.row_version:
        raise conflict("Plan was modified elsewhere - reload and retry (stale rowVersion)")
    if await _name_taken(db, user_id, data.name, exclude=plan.id):
        raise conflict("A plan with this name already exists")
    for field in _PLAN_FIELDS:
        setattr(plan, field, getattr(data, field))
    plan.row_version = plan.row_version + 1
    await commit_or_conflict(db, "A plan with this name already exists")
    await db.refresh(plan)
    _log.info("fp plan updated", plan_id=str(plan.id), row_version=plan.row_version)
    return await build_detail(db, plan)


async def delete_plan(db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID) -> None:
    plan = await get_plan_or_404(db, plan_id, user_id)
    await db.delete(plan)  # DB-level ON DELETE CASCADE removes every child row
    await db.commit()
    _log.info("fp plan deleted", plan_id=str(plan_id))


async def _copy_name(db: AsyncSession, user_id: uuid.UUID, source_name: str) -> str:
    base = f"{source_name[:240]} (copy)"
    if not await _name_taken(db, user_id, base):
        return base
    for n in range(2, 1000):
        candidate = f"{base} {n}"
        if not await _name_taken(db, user_id, candidate):
            return candidate
    raise conflict("Could not derive a unique plan name; please supply one")


async def copy_plan(db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID, data: CopyPlanIn) -> PlanDetail:
    source = await get_plan_or_404(db, plan_id, user_id)
    if await count_where(db, FpPlan, FpPlan.user_id == user_id) >= get_settings().fp_max_plans:
        raise conflict("Plan limit reached")
    if data.name is not None:
        if await _name_taken(db, user_id, data.name):
            raise conflict("A plan with this name already exists")
        name = data.name
    else:
        name = await _copy_name(db, user_id, source.name)

    values = column_values(source, exclude={"user_id", "name", "row_version"})
    new_plan = FpPlan(user_id=user_id, name=name, row_version=1, **values)
    db.add(new_plan)
    await flush_or_conflict(db, "A plan with this name already exists")

    for rule in (await db.execute(select(FpPlanItemTypeRule).where(FpPlanItemTypeRule.plan_id == source.id))).scalars():
        db.add(
            FpPlanItemTypeRule(
                plan_id=new_plan.id, item_type_id=rule.item_type_id, user_id=user_id, included=rule.included
            )
        )

    id_map: dict[str, str] = {}
    items = (
        await db.execute(
            select(FpPlanItem)
            .where(FpPlanItem.plan_id == source.id, FpPlanItem.user_id == user_id)
            .order_by(FpPlanItem.order_index, FpPlanItem.created_at, FpPlanItem.id)
        )
    ).scalars()
    for item in items:
        clone = FpPlanItem(user_id=user_id, **{**column_values(item, exclude={"user_id", "plan_id"}), "plan_id": new_plan.id})
        clone.id = uuid.uuid4()
        id_map[str(item.id)] = str(clone.id)
        db.add(clone)

    for stream in (
        await db.execute(
            select(FpPlanIncomeStream).where(FpPlanIncomeStream.plan_id == source.id, FpPlanIncomeStream.user_id == user_id)
        )
    ).scalars():
        db.add(
            FpPlanIncomeStream(
                user_id=user_id, **{**column_values(stream, exclude={"user_id", "plan_id"}), "plan_id": new_plan.id}
            )
        )

    for expense in (
        await db.execute(
            select(FpPlanExpense).where(FpPlanExpense.plan_id == source.id, FpPlanExpense.user_id == user_id)
        )
    ).scalars():
        db.add(
            FpPlanExpense(
                user_id=user_id, **{**column_values(expense, exclude={"user_id", "plan_id"}), "plan_id": new_plan.id}
            )
        )

    if data.include_scenarios:
        for scenario in (
            await db.execute(select(FpScenario).where(FpScenario.plan_id == source.id, FpScenario.user_id == user_id))
        ).scalars():
            db.add(
                FpScenario(
                    user_id=user_id,
                    plan_id=new_plan.id,
                    name=scenario.name,
                    description=scenario.description,
                    overrides=remap_override_item_ids(scenario.overrides, id_map),
                )
            )

    await commit_or_conflict(db, "Plan copy conflicts with existing data")
    await db.refresh(new_plan)
    _log.info("fp plan copied", source_plan_id=str(source.id), plan_id=str(new_plan.id), items=len(id_map))
    return await build_detail(db, new_plan)

