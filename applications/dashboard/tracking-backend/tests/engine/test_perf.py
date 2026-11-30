"""Performance budgets (design 9): 100 items x 60 years.

Run on their own with ``pytest -m perf``; they also run in the normal suite
because the budgets are generous enough for CI hardware.
"""

from __future__ import annotations

import statistics
import time
from dataclasses import replace
from decimal import Decimal as D

import pytest

from app.engine import (
    AssetIn,
    ExpenseIn,
    IncomeStreamIn,
    LiabilityIn,
    run_projection,
    solve_extra_monthly_savings,
    solve_max_sustainable_income,
    solve_required_return,
    solve_retirement_age,
)

from .factories import make_input

pytestmark = pytest.mark.perf


def _big():
    assets = tuple(
        AssetIn(f"a{i}", D(20000 + i * 1000), D("0.04") + D(i % 5) / 100, is_liquid=i % 7 != 0, withdrawal_priority=i % 9, order_index=i)
        for i in range(80)
    )
    liabilities = tuple(
        LiabilityIn(f"l{i}", D(300000 + i * 10000), D("0.05"), monthly_payment=D(4000 + 100 * i)) for i in range(10)
    )
    streams = tuple(IncomeStreamIn(f"s{i}", D(20000), real_growth_rate=D("0.01")) for i in range(5))
    expenses = tuple(
        ExpenseIn(f"e{i}", D(50000), "recurring", 2026 + i, 2050 + i, "every_n_years", 2 + i % 3) for i in range(5)
    )
    return make_input(
        age=35,
        retirement_age=60,
        lifespan_age=95,
        inflation="0.03",
        default_return="0.05",
        living="60000",
        target="50000",
        assets=assets,
        liabilities=liabilities,
        income_streams=streams,
        expenses=expenses,
    )


def _timed(fn, repeats: int) -> list[float]:
    out = []
    for _ in range(repeats):
        t0 = time.perf_counter()
        fn()
        out.append(time.perf_counter() - t0)
    return out


def test_single_projection_is_under_50ms():
    inp = _big()
    run_projection(inp)  # warm-up
    assert statistics.median(_timed(lambda: run_projection(inp), 5)) < 0.05


def test_six_run_compare_is_under_500ms():
    inp = _big()
    variants = [inp] + [replace(inp, retirement_age=57 + i) for i in range(5)]
    assert min(_timed(lambda: [run_projection(v) for v in variants], 3)) < 0.5


@pytest.mark.parametrize(
    "solver",
    [solve_retirement_age, solve_extra_monthly_savings, solve_max_sustainable_income, solve_required_return],
)
def test_solver_p95_under_2_seconds(solver):
    inp = _big()
    samples = sorted(_timed(lambda: solver(inp), 5))
    assert samples[-1] < 2.0  # p95 of 5 samples == the slowest
