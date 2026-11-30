"""Solver orchestration: ownership, base-scenario application, bounded
concurrency, thread-pool execution with a time budget, confirmation run and
optional "save as scenario".

Logging: lever, status, iterations, evaluations, duration - never amounts.
"""

from __future__ import annotations

import asyncio
import copy
import time
import uuid
import weakref
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Any

import anyio
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.engine import (
    EngineError,
    EngineInput,
    SolveOutcome,
    apply_overrides,
    run_projection,
    solve_extra_monthly_savings,
    solve_income_increase,
    solve_max_sustainable_income,
    solve_required_return,
    solve_retirement_age,
)
from app.engine import (
    LEVER_EXTRA_SAVINGS,
    LEVER_INCOME_INCREASE,
    LEVER_MAX_INCOME,
    LEVER_REQUIRED_RETURN,
    LEVER_RETIREMENT_AGE,
)
from app.models.fp_scenario import FpScenario
from app.schemas.financial_plan.overrides import Overrides
from app.schemas.financial_plan.projection import SummaryOut
from app.schemas.financial_plan.solve import ClosestOut, SolveRequest, SolveResult

from .asset_resolver import LiveValueResolver
from .common import count_where, today_bangkok
from .errors import FpError, bad_request, conflict, from_engine_error
from .input_builder import build_engine_input
from .ownership import get_plan_or_404, get_scenario_or_404
from .projection_service import summary_out
from .scenario_service import (
    create_scenario_row,
    filter_missing_warnings,
    scenario_name_taken,
    stored_to_overrides,
    to_engine_overrides,
)

_log = get_logger("fp.solve")

_semaphores: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore]" = weakref.WeakKeyDictionary()


def _semaphore() -> asyncio.Semaphore:
    """Process-wide cap on concurrent solver runs (one semaphore per loop)."""
    loop = asyncio.get_running_loop()
    sem = _semaphores.get(loop)
    if sem is None:
        sem = asyncio.Semaphore(get_settings().fp_solver_concurrency)
        _semaphores[loop] = sem
    return sem


def _dispatch(lever: str, inp: EngineInput, should_stop: Callable[[], bool]) -> SolveOutcome:
    if lever == LEVER_RETIREMENT_AGE:
        return solve_retirement_age(inp, should_stop=should_stop)
    if lever == LEVER_EXTRA_SAVINGS:
        return solve_extra_monthly_savings(inp, should_stop=should_stop)
    if lever == LEVER_INCOME_INCREASE:
        return solve_income_increase(inp, should_stop=should_stop)
    if lever == LEVER_MAX_INCOME:
        return solve_max_sustainable_income(inp, should_stop=should_stop)
    if lever == LEVER_REQUIRED_RETURN:
        return solve_required_return(inp, should_stop=should_stop)
    raise bad_request(f"Unknown lever {lever!r}")  # pragma: no cover - schema guards this


def _overrides_with_solution(
    base_stored: dict[str, Any] | None, lever: str, outcome: SolveOutcome
) -> Overrides:
    """Base scenario overrides (if any) with the lever's own field set to the
    solved value - the scenario that reproduces the solver's answer."""
    stored = copy.deepcopy(base_stored) if base_stored else {}
    value = outcome.override_value
    assert value is not None
    stored["schemaVersion"] = 1
    if lever == LEVER_RETIREMENT_AGE:
        stored["retirementAge"] = int(value)
    elif lever == LEVER_EXTRA_SAVINGS:
        stored.setdefault("cashFlow", {})["extraMonthlySavings"] = float(value)
    elif lever == LEVER_INCOME_INCREASE:
        cash = stored.setdefault("cashFlow", {})
        if cash.get("incomeIncreasePercent") is not None:
            raise bad_request("Cannot save: the base scenario uses incomeIncreasePercent (exclusive with a monthly amount)")
        cash["incomeIncreaseMonthly"] = float(value)
    elif lever == LEVER_MAX_INCOME:
        income = stored.setdefault("retirementIncome", {})
        income.pop("targetReductionPercent", None)
        income["targetMonthlyIncome"] = float(value)
    elif lever == LEVER_REQUIRED_RETURN:
        invest = stored.setdefault("investmentReturn", {})
        current = Decimal(str(invest.get("returnShift", 0)))
        invest["returnShift"] = float(current + value)
    try:
        return Overrides.model_validate(stored)
    except ValidationError as exc:
        raise bad_request("Cannot save the solution as a scenario: resulting overrides are out of range") from exc


async def solve_plan(
    db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID, request: SolveRequest
) -> SolveResult:
    settings = get_settings()
    plan = await get_plan_or_404(db, plan_id, user_id)

    save = request.save_as_scenario
    if save is not None:
        # Validate every save-as-scenario precondition BEFORE any solving work.
        if await scenario_name_taken(db, plan.id, save.name):
            raise conflict("A scenario with this name already exists in this plan")
        if await count_where(db, FpScenario, FpScenario.plan_id == plan.id) >= settings.fp_max_scenarios_per_plan:
            raise conflict("Scenario limit reached")

    as_of: date | None = request.params.as_of_date if request.params else None
    resolver = LiveValueResolver(db, user_id)
    built = await build_engine_input(db, plan, as_of=as_of or today_bangkok(), resolver=resolver)

    base_stored: dict[str, Any] | None = None
    base_input = built.engine_input
    if request.base_scenario_id is not None:
        base_scenario = await get_scenario_or_404(db, request.base_scenario_id, plan)
        base_stored = base_scenario.overrides
        base_input, warns = apply_overrides(
            built.engine_input, to_engine_overrides(stored_to_overrides(base_stored))
        )
        scenario_warnings = filter_missing_warnings(warns, built.all_item_ids)
    else:
        scenario_warnings = []

    if save is not None and request.lever == LEVER_INCOME_INCREASE and base_stored is not None:
        if (base_stored.get("cashFlow") or {}).get("incomeIncreasePercent") is not None:
            raise bad_request(
                "Cannot save: the base scenario uses incomeIncreasePercent (exclusive with a monthly amount)"
            )

    # End the read transaction NOW: the pooled connection must not stay checked
    # out (idle in transaction) while this request queues for a solver slot.
    await db.commit()

    def work() -> tuple[SolveOutcome, Any]:
        # The solve budget starts when the worker starts - never during queueing.
        deadline = time.monotonic() + settings.fp_solver_timeout_seconds

        def should_stop() -> bool:
            return time.monotonic() > deadline

        outcome = _dispatch(request.lever, base_input, should_stop)
        confirm = (
            run_projection(outcome.confirm_input) if outcome.confirm_input is not None else None
        )
        return outcome, confirm

    started = time.perf_counter()
    try:
        with anyio.fail_after(settings.fp_solver_queue_timeout_seconds):
            await _semaphore().acquire()
    except TimeoutError as exc:
        _log.warning("fp solver saturated", plan_id=str(plan.id), lever=request.lever)
        raise FpError(503, "The solver is busy - please retry shortly", headers={"Retry-After": "5"}) from exc
    try:
        outcome, confirm = await anyio.to_thread.run_sync(work)
    except EngineError as exc:
        raise from_engine_error(exc) from exc
    finally:
        _semaphore().release()
    duration_ms = round((time.perf_counter() - started) * 1000, 1)
    _log.info(
        "fp solve completed",
        plan_id=str(plan.id),
        lever=request.lever,
        status=outcome.status,
        iterations=outcome.iterations,
        evaluations=outcome.evaluations,
        duration_ms=duration_ms,
    )

    saved_id: uuid.UUID | None = None
    if save is not None and outcome.status in ("solved", "already_met") and outcome.override_value is not None:
        try:
            overrides = _overrides_with_solution(base_stored, request.lever, outcome)
        except HTTPException:
            # The solve already ran: keep its result and say why nothing was saved.
            outcome.warnings.append({"code": "SCENARIO_NOT_SAVED"})
        else:
            scenario: FpScenario = await create_scenario_row(
                db, plan, name=save.name, description=f"Created by solver ({request.lever})", overrides=overrides
            )
            saved_id = scenario.id

    confirmed: SummaryOut | None = summary_out(confirm.summary) if confirm is not None else None
    closest = (
        ClosestOut(value=outcome.closest_value, unmet_need_real=outcome.closest_unmet_real)
        if outcome.closest_value is not None and outcome.closest_unmet_real is not None
        else None
    )
    return SolveResult(
        lever=outcome.lever,
        status=outcome.status,  # type: ignore[arg-type]
        value=outcome.value,
        unit=outcome.unit,
        baseline_value=outcome.baseline_value,
        iterations=outcome.iterations,
        evaluations=outcome.evaluations,
        tolerance=outcome.tolerance,
        reason=outcome.reason,
        target_reduction=outcome.target_reduction,
        confirmed_summary=confirmed,
        closest=closest,
        warnings=[*scenario_warnings, *outcome.warnings],
        saved_scenario_id=saved_id,
    )
