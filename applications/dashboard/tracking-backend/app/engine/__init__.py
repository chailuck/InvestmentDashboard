"""Pure Decimal projection engine for the Personal Financial Plan (ADR-028).

This package deliberately has NO dependency on the rest of ``app`` (no DB, no
FastAPI, no structlog, no settings) and uses no floats. It is unit-testable
without any infrastructure; ``tests/engine/test_import_boundary.py`` enforces
the boundary.
"""

from .age import age_on
from .models import (
    AssetIn,
    EngineError,
    EngineInput,
    EngineOverrides,
    ExpenseIn,
    FastResult,
    IncomeStreamIn,
    LiabilityIn,
    NominalReal,
    ProjectionOutput,
    Summary,
    YearRow,
)
from .overrides import apply_overrides, referenced_item_ids
from .projection import blended_return, run_fast, run_projection
from .solvers import (
    LEVER_EXTRA_SAVINGS,
    LEVER_INCOME_INCREASE,
    LEVER_MAX_INCOME,
    LEVER_REQUIRED_RETURN,
    LEVER_RETIREMENT_AGE,
    LEVERS,
    SolveOutcome,
    solve_extra_monthly_savings,
    solve_income_increase,
    solve_max_sustainable_income,
    solve_required_return,
    solve_retirement_age,
)

__all__ = [
    "AssetIn",
    "EngineError",
    "EngineInput",
    "EngineOverrides",
    "ExpenseIn",
    "FastResult",
    "IncomeStreamIn",
    "LEVERS",
    "LEVER_EXTRA_SAVINGS",
    "LEVER_INCOME_INCREASE",
    "LEVER_MAX_INCOME",
    "LEVER_REQUIRED_RETURN",
    "LEVER_RETIREMENT_AGE",
    "LiabilityIn",
    "NominalReal",
    "ProjectionOutput",
    "SolveOutcome",
    "Summary",
    "YearRow",
    "age_on",
    "apply_overrides",
    "blended_return",
    "referenced_item_ids",
    "run_fast",
    "run_projection",
    "solve_extra_monthly_savings",
    "solve_income_increase",
    "solve_max_sustainable_income",
    "solve_required_return",
    "solve_retirement_age",
]
