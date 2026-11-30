"""DB rows -> ``EngineInput`` (frozen, Decimal). The only bridge between the
persistence layer and the pure engine.

Resolution rules: effective inclusion (override > type rule > included),
effective amount (manual | frozen | live | cache) with warnings, effective
retirement target (explicit target > fixed amount > ratio * current expense).
Read-only: this module never writes (cache write-through lives in
``item_service``).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.engine import AssetIn, EngineInput, ExpenseIn, IncomeStreamIn, LiabilityIn
from app.models.fp_plan import FpPlan
from app.models.fp_plan_expense import FpPlanExpense
from app.models.fp_plan_income_stream import FpPlanIncomeStream
from app.models.fp_plan_item import FpPlanItem

from .asset_resolver import LiveValueResolver
from .errors import precondition_failed
from .item_service import effective_included, fetch_items, load_rules
from .plan_service import effective_target_monthly_income
from .profile_service import get_dob


@dataclass
class BuiltInput:
    engine_input: EngineInput
    warnings: list[dict] = field(default_factory=list)
    included_items: int = 0
    excluded_items: int = 0
    as_of_by_item: list[dict] = field(default_factory=list)
    all_item_ids: set[str] = field(default_factory=set)


async def build_engine_input(
    db: AsyncSession,
    plan: FpPlan,
    *,
    as_of: date,
    resolver: LiveValueResolver,
) -> BuiltInput:
    user_id: uuid.UUID = plan.user_id
    items = await fetch_items(db, plan)
    if len(items) > get_settings().fp_max_items_per_plan:
        raise precondition_failed("TOO_MANY_ITEMS", "The plan has more items than the projection supports")

    rules = await load_rules(db, plan)
    resolved = await resolver.resolve_items(items)
    dob = await get_dob(db, user_id)

    streams = list(
        (
            await db.execute(
                select(FpPlanIncomeStream)
                .where(FpPlanIncomeStream.plan_id == plan.id, FpPlanIncomeStream.user_id == user_id)
                .order_by(FpPlanIncomeStream.order_index, FpPlanIncomeStream.id)
            )
        ).scalars()
    )
    expenses = list(
        (
            await db.execute(
                select(FpPlanExpense)
                .where(
                    FpPlanExpense.plan_id == plan.id,
                    FpPlanExpense.user_id == user_id,
                    FpPlanExpense.enabled.is_(True),
                )
                .order_by(FpPlanExpense.start_year, FpPlanExpense.id)
            )
        ).scalars()
    )

    built = BuiltInput(engine_input=None, all_item_ids={str(i.id) for i in items})  # type: ignore[arg-type]
    assets: list[AssetIn] = []
    liabilities: list[LiabilityIn] = []
    for item in items:
        if not effective_included(item, rules):
            built.excluded_items += 1
            continue
        built.included_items += 1
        value = resolved[item.id]
        built.as_of_by_item.append({"planItemId": str(item.id), "asOf": value.as_of, "valueSource": value.source})
        if item.source == "tracking" and not item.is_frozen:
            if value.link_broken:
                built.warnings.append({"code": "LINK_BROKEN", "planItemId": str(item.id)})
            elif value.no_data:
                built.warnings.append({"code": "NO_TRACKING_DATA", "planItemId": str(item.id)})
        if item.kind == "asset":
            assets.append(
                AssetIn(
                    id=str(item.id),
                    balance=value.amount,
                    return_rate=item.return_rate,
                    is_liquid=item.is_liquid,
                    withdrawal_priority=item.withdrawal_priority,
                    order_index=item.order_index,
                )
            )
        else:
            liabilities.append(
                LiabilityIn(
                    id=str(item.id),
                    balance=value.amount,
                    interest_rate=item.interest_rate if item.interest_rate is not None else Decimal(0),
                    monthly_payment=item.monthly_payment,
                    remaining_term_months=item.remaining_term_months,
                )
            )

    built.engine_input = EngineInput(
        as_of=as_of,
        date_of_birth=dob,
        retirement_age=plan.retirement_age,
        lifespan_age=plan.lifespan_age,
        inflation_rate=plan.inflation_rate,
        default_return_rate=plan.default_return_rate,
        current_living_expense_monthly=plan.current_living_expense_monthly,
        target_monthly_income=effective_target_monthly_income(plan),
        assets=tuple(assets),
        liabilities=tuple(liabilities),
        income_streams=tuple(
            IncomeStreamIn(
                id=str(s.id),
                amount_monthly=s.amount_monthly,
                start_age=s.start_age,
                end_mode=s.end_mode,
                end_age=s.end_age,
                real_growth_rate=s.real_growth_rate,
            )
            for s in streams
        ),
        expenses=tuple(
            ExpenseIn(
                id=str(e.id),
                amount=e.amount,
                kind=e.kind,
                start_year=e.start_year,
                end_year=e.end_year,
                frequency=e.frequency,
                interval_years=e.interval_years,
                real_growth_rate=e.real_growth_rate,
            )
            for e in expenses
        ),
    )
    return built
