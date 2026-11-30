"""Projection and scenario-comparison orchestration.

Flow: ownership -> build the engine input from DB rows (read-only, balances
resolved ONCE per request) -> apply scenario overrides on the in-memory copy
-> run the pure engine in a worker thread -> map to the response schema.
Nothing is persisted; the base rows and base ``EngineInput`` are never
mutated.
"""

from __future__ import annotations

import time
import uuid
from datetime import date

import anyio

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.engine import (
    EngineError,
    EngineInput,
    EngineOverrides,
    ProjectionOutput,
    Summary,
    apply_overrides,
    run_projection,
)
from app.schemas.financial_plan.projection import (
    AsOfByItemOut,
    CompareDeltaOut,
    CompareRequest,
    CompareResult,
    CompareRunOut,
    CompareYearOut,
    InputsEchoOut,
    ItemBalanceOut,
    NominalRealOut,
    ProjectionRequest,
    ProjectionResult,
    SummaryOut,
    VsBaseOut,
    YearOut,
)

from .asset_resolver import LiveValueResolver
from .common import today_bangkok
from .errors import bad_request, from_engine_error
from .input_builder import BuiltInput, build_engine_input
from .ownership import get_plan_or_404, get_scenario_or_404
from .scenario_service import (
    filter_missing_warnings,
    resolve_run_overrides,
    stored_to_overrides,
    to_engine_overrides,
)

_log = get_logger("fp.projection")


def summary_out(s: Summary) -> SummaryOut:
    def nr(x) -> NominalRealOut:
        return NominalRealOut(nominal=x.nominal, real=x.real)

    return SummaryOut(
        meets_target=s.meets_target,
        depletion_age=s.depletion_age,
        effective_target_monthly_income_today=s.effective_target_monthly_income_today,
        required_capital=nr(s.required_capital),
        projected_at_retirement=nr(s.projected_at_retirement),
        funded_ratio=s.funded_ratio,
        shortfall=nr(s.shortfall),
        surplus=nr(s.surplus),
        ending_balance=nr(s.ending_balance),
        blended_return_rate=s.blended_return_rate,
        net_worth_now=s.net_worth_now,
        unmet_need_total=nr(s.unmet_need_total),
    )


def _years_out(output: ProjectionOutput, detail_items: bool) -> list[YearOut]:
    years: list[YearOut] = []
    for y in output.years:
        common = dict(
            year=y.year,
            age=y.age,
            phase=y.phase,
            income_nominal=y.income,
            living_expense_nominal=y.living_expense,
            future_expense_nominal=y.future_expense,
            liability_payment_nominal=y.liability_payment,
            net_cash_flow_nominal=y.net_cash_flow,
            withdrawal_nominal=y.withdrawal,
            unmet_need_nominal=y.unmet_need,
            assets_end_nominal=y.assets_end,
            liabilities_end_nominal=y.liabilities_end,
            net_worth_end_nominal=y.net_worth_end,
            deflator=y.deflator,
            assets_end_real=y.assets_end_real,
            net_worth_end_real=y.net_worth_end_real,
        )
        if detail_items:
            common["savings_pool_end_nominal"] = y.savings_pool_end
            common["by_item"] = [
                ItemBalanceOut(plan_item_id=uuid.UUID(i), end_nominal=v) for i, v in (y.by_item or ())
            ]
        years.append(YearOut(**common))
    return years


async def _prepare(
    db: AsyncSession,
    user_id: uuid.UUID,
    plan_id: uuid.UUID,
    as_of: date | None,
    resolver: LiveValueResolver,
):
    plan = await get_plan_or_404(db, plan_id, user_id)
    built = await build_engine_input(db, plan, as_of=as_of or today_bangkok(), resolver=resolver)
    return plan, built


def _apply(built: BuiltInput, overrides: EngineOverrides | None) -> tuple[EngineInput, list[dict]]:
    if overrides is None:
        return built.engine_input, []
    inp, warns = apply_overrides(built.engine_input, overrides)
    return inp, filter_missing_warnings(warns, built.all_item_ids)


async def project_plan(
    db: AsyncSession,
    user_id: uuid.UUID,
    plan_id: uuid.UUID,
    request: ProjectionRequest,
    *,
    detail_items: bool = False,
) -> ProjectionResult:
    if request.overrides is not None and request.scenario_id is not None:
        raise bad_request("Provide either overrides or scenarioId, not both")
    resolver = LiveValueResolver(db, user_id)
    plan, built = await _prepare(db, user_id, plan_id, request.as_of_date, resolver)
    overrides, scenario_id = await resolve_run_overrides(
        db, plan, scenario_id=request.scenario_id, inline=request.overrides
    )
    inp, scenario_warnings = _apply(built, overrides)

    started = time.perf_counter()
    try:
        output = await anyio.to_thread.run_sync(lambda: run_projection(inp, include_items=detail_items))
    except EngineError as exc:
        raise from_engine_error(exc) from exc
    _log.info(
        "fp projection computed",
        plan_id=str(plan.id),
        years=len(output.years),
        items=built.included_items,
        duration_ms=round((time.perf_counter() - started) * 1000, 1),
    )

    warnings = [*built.warnings, *scenario_warnings, *output.warnings]
    return ProjectionResult(
        plan_id=plan.id,
        scenario_id=scenario_id,
        as_of_date=inp.as_of,
        current_age=output.current_age,
        retirement_age=output.retirement_age,
        lifespan_age=output.lifespan_age,
        inflation_rate=output.inflation_rate,
        summary=summary_out(output.summary),
        years=_years_out(output, detail_items),
        warnings=warnings,
        inputs_echo=InputsEchoOut(
            included_items=built.included_items,
            excluded_items=built.excluded_items,
            as_of_by_item=[
                AsOfByItemOut(plan_item_id=uuid.UUID(r["planItemId"]), as_of=r["asOf"], value_source=r["valueSource"])
                for r in built.as_of_by_item
            ],
        ),
    )


async def compare_plan(
    db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID, request: CompareRequest
) -> CompareResult:
    resolver = LiveValueResolver(db, user_id)
    plan, built = await _prepare(db, user_id, plan_id, request.as_of_date, resolver)

    scenarios = []
    for scenario_id in request.scenario_ids:
        scenarios.append(await get_scenario_or_404(db, scenario_id, plan))

    runs: list[tuple[str, uuid.UUID | None, EngineInput]] = [("Base", None, built.engine_input)]
    for scenario in scenarios:
        inp, _ = _apply(built, to_engine_overrides(stored_to_overrides(scenario.overrides)))
        runs.append((scenario.name, scenario.id, inp))

    def compute() -> list[ProjectionOutput]:
        return [run_projection(inp) for _, _, inp in runs]

    try:
        outputs = await anyio.to_thread.run_sync(compute)
    except EngineError as exc:
        raise from_engine_error(exc) from exc

    base_out = outputs[0]
    run_models: list[CompareRunOut] = []
    deltas: list[CompareDeltaOut] = []
    for index, ((label, scenario_id, _), out) in enumerate(zip(runs, outputs)):
        if index == 0 and not request.include_base:
            pass
        else:
            run_models.append(
                CompareRunOut(
                    label=label,
                    scenario_id=scenario_id,
                    summary=summary_out(out.summary),
                    years=[
                        CompareYearOut(
                            year=y.year,
                            age=y.age,
                            assets_end_real=y.assets_end_real,
                            assets_end_nominal=y.assets_end,
                            net_worth_end_real=y.net_worth_end_real,
                        )
                        for y in out.years
                    ],
                )
            )
        if index == 0:
            continue
        b, s = base_out.summary, out.summary
        deltas.append(
            CompareDeltaOut(
                scenario_id=scenario_id,  # type: ignore[arg-type]
                vs_base=VsBaseOut(
                    retirement_age=out.retirement_age,
                    depletion_age_delta=(
                        s.depletion_age - b.depletion_age
                        if s.depletion_age is not None and b.depletion_age is not None
                        else None
                    ),
                    funded_ratio_delta=(
                        s.funded_ratio - b.funded_ratio
                        if s.funded_ratio is not None and b.funded_ratio is not None
                        else None
                    ),
                    shortfall_real_delta=s.shortfall.real - b.shortfall.real,
                    required_capital_real_delta=s.required_capital.real - b.required_capital.real,
                    ending_balance_real_delta=s.ending_balance.real - b.ending_balance.real,
                ),
            )
        )
    _log.info("fp compare computed", plan_id=str(plan.id), runs=len(runs))
    return CompareResult(as_of_date=built.engine_input.as_of, runs=run_models, deltas=deltas)
