"""Scenario CRUD, override validation and schema -> engine conversion.

Validation split (see ``schemas/financial_plan/overrides.py``): structure is
422 (Pydantic); the rules below are business rules -> 400, or 404 when a
referenced plan item does not exist / is not the caller's (existence never
revealed). Stored scenarios whose items were deleted later are NOT errors:
the engine ignores stale references and reports ``SCENARIO_ITEM_MISSING``.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.engine import EngineOverrides
from app.models.fp_plan import FpPlan
from app.models.fp_plan_item import FpPlanItem
from app.models.fp_scenario import FpScenario
from app.schemas.financial_plan.overrides import Overrides
from app.schemas.financial_plan.scenario import ScenarioInput

from .common import commit_or_conflict, count_where
from .errors import bad_request, conflict, not_found
from .ownership import get_plan_or_404, get_scenario_or_404, lock_plan

_log = get_logger("fp.scenarios")

_ITEM_KEYS = (
    ("cashFlow", "debtPaydownLumpSum"),
    ("cashFlow", "extraMonthlyDebtPayment"),
    ("investmentReturn", "itemReturns"),
)


# ── schema <-> engine ───────────────────────────────────────────────────────


def to_engine_overrides(o: Overrides) -> EngineOverrides:
    cf = o.cash_flow
    ri = o.retirement_income
    ir = o.investment_return
    zero = Decimal(0)
    lump = (cf.debt_paydown_lump_sum or []) if cf else []
    extra_pay = (cf.extra_monthly_debt_payment or []) if cf else []
    item_returns = (ir.item_returns or []) if ir else []
    return EngineOverrides(
        retirement_age=o.retirement_age,
        extra_monthly_savings=(cf.extra_monthly_savings if cf and cf.extra_monthly_savings is not None else zero),
        income_increase_monthly=(
            cf.income_increase_monthly if cf and cf.income_increase_monthly is not None else zero
        ),
        income_increase_percent=cf.income_increase_percent if cf else None,
        living_expense_reduction_percent=(
            cf.living_expense_reduction_percent if cf and cf.living_expense_reduction_percent is not None else zero
        ),
        debt_paydown_lump_sum=tuple((str(x.plan_item_id), x.amount) for x in lump),
        extra_monthly_debt_payment=tuple((str(x.plan_item_id), x.amount) for x in extra_pay),
        target_monthly_income=ri.target_monthly_income if ri else None,
        target_reduction_percent=ri.target_reduction_percent if ri else None,
        return_shift=(ir.return_shift if ir and ir.return_shift is not None else zero),
        default_return_rate=ir.default_return_rate if ir else None,
        item_returns=tuple((str(x.plan_item_id), x.return_rate) for x in item_returns),
    )


def stored_to_overrides(stored: dict[str, Any]) -> Overrides:
    return Overrides.model_validate(stored)


def referenced_ids_in_stored(stored: dict[str, Any]) -> set[str]:
    ids: set[str] = set()
    for section, key in _ITEM_KEYS:
        for entry in (stored.get(section) or {}).get(key) or []:
            if isinstance(entry, dict) and entry.get("planItemId"):
                ids.add(str(entry["planItemId"]))
    return ids


def remap_override_item_ids(stored: dict[str, Any], mapping: dict[str, str]) -> dict[str, Any]:
    """Deep-copy ``stored`` rewriting every planItemId through ``mapping``
    (plan copy). Ids absent from the mapping are left untouched (stale refs)."""
    import copy

    out = copy.deepcopy(stored)
    for section, key in _ITEM_KEYS:
        for entry in (out.get(section) or {}).get(key) or []:
            if isinstance(entry, dict) and entry.get("planItemId") in mapping:
                entry["planItemId"] = mapping[entry["planItemId"]]
    return out


# ── validation (business rules) ──────────────────────────────────────────────


async def validate_overrides(db: AsyncSession, plan: FpPlan, o: Overrides) -> None:
    cf, ri = o.cash_flow, o.retirement_income
    if cf and cf.income_increase_monthly is not None and cf.income_increase_percent is not None:
        raise bad_request("incomeIncreaseMonthly and incomeIncreasePercent are mutually exclusive")
    if ri and ri.target_monthly_income is not None and ri.target_reduction_percent is not None:
        raise bad_request("targetMonthlyIncome and targetReductionPercent are mutually exclusive")
    if o.retirement_age is not None and o.retirement_age >= plan.lifespan_age:
        raise bad_request("retirementAge must be less than the plan lifespanAge")

    wanted: dict[uuid.UUID, str] = {}  # id -> required kind
    if cf:
        for entry in cf.debt_paydown_lump_sum or []:
            wanted[entry.plan_item_id] = "liability"
        for entry in cf.extra_monthly_debt_payment or []:
            wanted[entry.plan_item_id] = "liability"
    asset_ids = {e.plan_item_id for e in (o.investment_return.item_returns or [])} if o.investment_return else set()
    for item_id in asset_ids:
        if wanted.get(item_id) == "liability":
            raise bad_request("A plan item cannot be both a liability and an asset reference")
        wanted[item_id] = "asset"
    if not wanted:
        return

    rows = (
        await db.execute(
            select(FpPlanItem.id, FpPlanItem.plan_id, FpPlanItem.kind).where(
                FpPlanItem.id.in_(wanted.keys()), FpPlanItem.user_id == plan.user_id
            )
        )
    ).all()
    found = {r.id: r for r in rows}
    for item_id, kind in wanted.items():
        row = found.get(item_id)
        if row is None:  # nonexistent OR another user's: identical 404
            raise not_found("Plan item")
        if row.plan_id != plan.id:
            raise bad_request("Override references a plan item that belongs to another plan")
        if row.kind != kind:
            raise bad_request(f"Override references a plan item of the wrong kind (expected {kind})")


# ── CRUD ────────────────────────────────────────────────────────────────────


async def scenario_name_taken(db: AsyncSession, plan_id: uuid.UUID, name: str, exclude: uuid.UUID | None = None) -> bool:
    stmt = select(FpScenario.id).where(FpScenario.plan_id == plan_id, FpScenario.name == name)
    if exclude is not None:
        stmt = stmt.where(FpScenario.id != exclude)
    return (await db.execute(stmt.limit(1))).first() is not None


async def plan_item_ids(db: AsyncSession, plan: FpPlan) -> set[str]:
    rows = await db.execute(
        select(FpPlanItem.id).where(FpPlanItem.plan_id == plan.id, FpPlanItem.user_id == plan.user_id)
    )
    return {str(r) for r in rows.scalars()}


def has_missing_refs(stored: dict[str, Any], existing_ids: set[str]) -> bool:
    return bool(referenced_ids_in_stored(stored) - existing_ids)


async def list_scenarios(
    db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID
) -> list[tuple[FpScenario, bool]]:
    plan = await get_plan_or_404(db, plan_id, user_id)
    rows = list(
        (
            await db.execute(
                select(FpScenario)
                .where(FpScenario.plan_id == plan.id, FpScenario.user_id == user_id)
                .order_by(FpScenario.created_at.asc(), FpScenario.id.asc())
            )
        ).scalars()
    )
    existing = await plan_item_ids(db, plan)
    return [(r, has_missing_refs(r.overrides, existing)) for r in rows]


async def create_scenario_row(
    db: AsyncSession,
    plan: FpPlan,
    *,
    name: str,
    description: str | None,
    overrides: Overrides,
) -> FpScenario:
    # Idempotent row lock (also covers the solver's save-as-scenario path).
    await lock_plan(db, plan)
    if await count_where(db, FpScenario, FpScenario.plan_id == plan.id) >= get_settings().fp_max_scenarios_per_plan:
        raise conflict("Scenario limit reached")
    if await scenario_name_taken(db, plan.id, name):
        raise conflict("A scenario with this name already exists in this plan")
    scenario = FpScenario(
        user_id=plan.user_id,
        plan_id=plan.id,
        name=name,
        description=description,
        overrides=overrides.to_storage(),
    )
    db.add(scenario)
    await commit_or_conflict(db, "A scenario with this name already exists in this plan")
    await db.refresh(scenario)
    _log.info("fp scenario created", plan_id=str(plan.id), scenario_id=str(scenario.id))
    return scenario


async def create_scenario(
    db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID, data: ScenarioInput
) -> FpScenario:
    plan = await get_plan_or_404(db, plan_id, user_id, for_update=True)
    await validate_overrides(db, plan, data.overrides)
    return await create_scenario_row(
        db, plan, name=data.name, description=data.description, overrides=data.overrides
    )


async def get_scenario(
    db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID, scenario_id: uuid.UUID
) -> tuple[FpScenario, bool]:
    plan = await get_plan_or_404(db, plan_id, user_id)
    scenario = await get_scenario_or_404(db, scenario_id, plan)
    return scenario, has_missing_refs(scenario.overrides, await plan_item_ids(db, plan))


async def update_scenario(
    db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID, scenario_id: uuid.UUID, data: ScenarioInput
) -> FpScenario:
    plan = await get_plan_or_404(db, plan_id, user_id)
    scenario = await get_scenario_or_404(db, scenario_id, plan)
    await validate_overrides(db, plan, data.overrides)
    if await scenario_name_taken(db, plan.id, data.name, exclude=scenario.id):
        raise conflict("A scenario with this name already exists in this plan")
    scenario.name = data.name
    scenario.description = data.description
    scenario.overrides = data.overrides.to_storage()
    await commit_or_conflict(db, "A scenario with this name already exists in this plan")
    await db.refresh(scenario)
    _log.info("fp scenario updated", plan_id=str(plan.id), scenario_id=str(scenario.id))
    return scenario


async def delete_scenario(
    db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID, scenario_id: uuid.UUID
) -> None:
    plan = await get_plan_or_404(db, plan_id, user_id)
    scenario = await get_scenario_or_404(db, scenario_id, plan)
    await db.delete(scenario)
    await db.commit()
    _log.info("fp scenario deleted", plan_id=str(plan.id), scenario_id=str(scenario_id))


# ── run-time resolution ──────────────────────────────────────────────────────


async def resolve_run_overrides(
    db: AsyncSession,
    plan: FpPlan,
    *,
    scenario_id: uuid.UUID | None,
    inline: Overrides | None,
) -> tuple[EngineOverrides | None, uuid.UUID | None]:
    """Exactly one of ``scenario_id`` / ``inline`` (both -> 400, enforced by
    the caller). Inline overrides are fully validated; stored ones are trusted
    (stale item references degrade to warnings)."""
    if scenario_id is not None:
        scenario = await get_scenario_or_404(db, scenario_id, plan)
        return to_engine_overrides(stored_to_overrides(scenario.overrides)), scenario.id
    if inline is not None:
        await validate_overrides(db, plan, inline)
        return to_engine_overrides(inline), None
    return None, None


def filter_missing_warnings(warnings: Iterable[dict], existing_ids: set[str]) -> list[dict]:
    """Drop ``SCENARIO_ITEM_MISSING`` for ids that exist in the plan but are
    merely excluded from this run (not really missing)."""
    return [w for w in warnings if not (w.get("code") == "SCENARIO_ITEM_MISSING" and w.get("planItemId") in existing_ids)]
