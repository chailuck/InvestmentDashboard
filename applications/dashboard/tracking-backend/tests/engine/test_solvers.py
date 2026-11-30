"""Solver tests: brute-force equivalence, bounds, tolerance, unreachable /
already_met paths, fallback, iteration caps, timeout, confirmation."""

from __future__ import annotations

import random
from dataclasses import replace
from decimal import Decimal as D

import pytest

from app.engine import (
    AssetIn,
    EngineError,
    IncomeStreamIn,
    LiabilityIn,
    run_fast,
    solve_extra_monthly_savings,
    solve_income_increase,
    solve_max_sustainable_income,
    solve_required_return,
    solve_retirement_age,
)
from app.engine.solvers import MAX_BISECTION_ITERATIONS, bisect_real, integer_search

from .factories import dob_for_age, make_input


def _feasible(inp) -> bool:
    return run_fast(inp).feasible


# ── retirement age ────────────────────────────────────────────────────────


def _random_plan(rng: random.Random):
    age = rng.randint(30, 58)
    lifespan = rng.randint(max(age + 15, 70), 100)
    return make_input(
        age=age,
        retirement_age=rng.randint(max(age, 40), 65),
        lifespan_age=lifespan,
        inflation=rng.choice(["0", "0.02", "0.03"]),
        default_return=rng.choice(["0", "0.02", "0.05"]),
        living=str(rng.randint(5000, 40000)),
        target=str(rng.randint(5000, 50000)),
        asset=str(rng.randint(100_000, 12_000_000)),
        income_streams=(IncomeStreamIn("job", D(rng.randint(10000, 90000)), end_mode="retirement"),),
    )


def test_retirement_age_matches_brute_force_over_200_random_inputs():
    rng = random.Random(2026)
    checked = {"solved": 0, "already_met": 0, "unreachable": 0}
    for _ in range(200):
        inp = _random_plan(rng)
        age = 0
        from app.engine import age_on

        age = age_on(inp.date_of_birth, inp.as_of)
        lo, hi = min(max(age, 18), inp.lifespan_age - 1), inp.lifespan_age - 1
        brute = next((r for r in range(lo, hi + 1) if _feasible(replace(inp, retirement_age=r))), None)

        out = solve_retirement_age(inp)
        checked[out.status] += 1
        if brute is None:
            assert out.status == "unreachable" and out.value is None
            assert out.closest_value == D(hi) and out.closest_unmet_real > 0
        else:
            assert out.value == D(brute), (out.status, brute)
            assert out.status == ("already_met" if brute == lo else "solved")
            assert _feasible(out.confirm_input)
            assert out.override_value == D(brute)
        assert out.evaluations <= 16  # 2 endpoints + <= 7 probes + verify (<= 3) + precondition
    assert checked["solved"] > 20 and checked["unreachable"] > 5  # the sample exercises every path


def test_retirement_age_probe_count_is_logarithmic():
    inp = make_input(age=30, retirement_age=65, lifespan_age=100, asset="3000000", living="20000", target="30000")
    out = solve_retirement_age(inp)
    assert out.iterations <= 2 + 7 + 3


def test_integer_search_paths_and_linear_fallback():
    # monotone: classic bisection
    assert integer_search(lambda r: r >= 7, 3, 12)[:2] == (7, "solved")
    assert integer_search(lambda r: True, 3, 12)[:2] == (3, "already_met")
    assert integer_search(lambda r: False, 3, 12)[:2] == (None, "unreachable")

    # non-monotone: bisection answer 9 fails the neighbour spot-check -> linear scan
    value, status, probes = integer_search(lambda r: r in (9, 12), 3, 12)
    assert (value, status) == (9, "solved")
    assert probes > 10  # the linear fallback ran

    # verification of the transition itself contradicts -> fallback finds the smallest feasible
    calls = {"n": 0}

    def flaky(r: int) -> bool:
        calls["n"] += 1
        return r >= 8 and not (r == 8 and calls["n"] > 5)

    assert integer_search(flaky, 3, 12)[0] is not None

    # fallback that finds nothing
    seq = iter([False, True])  # lo infeasible, hi feasible, then always infeasible
    def never_again(r: int) -> bool:
        return next(seq, False)

    assert integer_search(never_again, 1, 4)[:2] == (None, "unreachable")


def test_bisect_real_respects_tolerance_and_iteration_cap():
    lo, hi, it = bisect_real(lambda x: x >= D("37.3"), D(0), D(100), D("0.5"), 60)
    assert hi - lo <= D("0.5") and lo < D("37.3") <= hi and it <= 8
    lo, hi, it = bisect_real(lambda x: x >= D("37.3"), D(0), D(100), D("0.0000001"), 5)
    assert it == 5 and hi - lo == D(100) / 2**5


def test_retirement_age_errors_surface_before_searching():
    with pytest.raises(EngineError) as exc:
        solve_retirement_age(replace(make_input(), date_of_birth=None))
    assert exc.value.code == "DOB_REQUIRED"


# ── savings / income ──────────────────────────────────────────────────────


def _needs_help():
    # age 40, retires 60, lifespan 85: shortfall that extra saving / income can fix
    return make_input(
        age=40,
        retirement_age=60,
        lifespan_age=85,
        inflation="0.02",
        default_return="0.04",
        living="30000",
        target="70000",
        asset="2000000",
        income_streams=(IncomeStreamIn("job", D("60000"), end_mode="retirement"),),
    )


@pytest.mark.parametrize(
    ("solver", "field"),
    [(solve_extra_monthly_savings, "extra_monthly_savings"), (solve_income_increase, "extra_monthly_income")],
)
def test_additive_solvers_find_the_minimum_whole_thb(solver, field):
    base = _needs_help()
    assert not _feasible(base)
    out = solver(base)
    assert out.status == "solved" and out.unit == "thb_per_month"
    value = out.value
    assert value == value.to_integral_value() and value > 0
    assert out.override_value == value and out.baseline_value == D(0)
    assert _feasible(replace(base, **{field: value}))  # feasible side
    assert not _feasible(replace(base, **{field: value - 2}))  # within the 1 THB tolerance of optimal
    assert _feasible(out.confirm_input) and out.tolerance == D(1)
    assert out.iterations <= MAX_BISECTION_ITERATIONS


@pytest.mark.parametrize("solver", [solve_extra_monthly_savings, solve_income_increase])
def test_additive_solvers_already_met_and_unreachable(solver):
    rich = make_input(age=40, retirement_age=60, lifespan_age=85, asset="900000000")
    out = solver(rich)
    assert out.status == "already_met" and out.value == D(0) and out.evaluations == 1

    hopeless = make_input(age=40, retirement_age=41, lifespan_age=120, target="10000000", asset="1000")
    out = solver(hopeless)
    assert out.status == "unreachable" and out.reason == "cap_reached"
    assert out.closest_value == D(10_000_000) and out.closest_unmet_real > 0
    assert out.confirm_input is None and out.value is None


def test_additive_solver_doubles_the_upper_bound_until_feasible():
    base = make_input(age=40, retirement_age=50, lifespan_age=90, target="150000", asset="1000", inflation="0")
    out = solve_extra_monthly_savings(base)
    assert out.status == "solved" and out.value > D("50000")  # needed the doubling loop
    assert _feasible(out.confirm_input)


# ── max sustainable income ────────────────────────────────────────────────


def test_max_sustainable_income_is_the_largest_feasible_target():
    base = make_input(age=60, retirement_age=60, lifespan_age=62, target="10000", asset="1000000")
    out = solve_max_sustainable_income(base)
    boundary = D("1000000") / 24  # 41,666.67
    assert out.status == "solved"
    assert boundary - 1 < out.value <= boundary and out.value == out.value.to_integral_value()
    assert _feasible(replace(base, target_monthly_income=out.value))
    assert not _feasible(replace(base, target_monthly_income=out.value + 2))
    assert out.target_reduction == D("10000") - out.value  # negative = room to raise
    assert out.target_reduction < 0 and out.baseline_value == D("10000")
    assert _feasible(out.confirm_input)


def test_max_sustainable_income_obligations_exceed_assets():
    base = make_input(
        age=60,
        retirement_age=60,
        lifespan_age=62,
        asset="1000",
        liabilities=(LiabilityIn("loan", D("5000000"), D("0"), monthly_payment=D("100000")),),
    )
    out = solve_max_sustainable_income(base)
    assert out.status == "unreachable" and out.reason == "obligations_exceed_assets"
    assert out.value is None and out.closest_value == D(0) and out.closest_unmet_real > 0


def test_max_sustainable_income_cap_reached_for_enormous_assets():
    base = make_input(age=60, retirement_age=60, lifespan_age=61, target="1000", asset="999999999999")
    out = solve_max_sustainable_income(base)
    assert out.status == "solved" and out.reason == "cap_reached"
    assert out.value == D(50_000_000) or out.value >= D(6_400_000)  # stopped at the search cap
    assert _feasible(out.confirm_input)


# ── required return ───────────────────────────────────────────────────────


def test_required_return_is_feasible_side_within_tolerance():
    base = make_input(
        age=55,
        retirement_age=60,
        lifespan_age=90,
        default_return="0.02",
        target="30000",
        asset="6000000",
        asset_rate="0.02",
    )
    assert not _feasible(base)
    out = solve_required_return(base)
    assert out.status == "solved" and out.unit == "rate"
    assert out.baseline_value == D("0.02") and out.tolerance == D("0.00001")
    assert _feasible(out.confirm_input)
    shift = out.override_value
    assert not _feasible(replace(base, return_shift=shift - D("0.00002")))
    assert out.value == D("0.02") + shift  # blended = baseline + d
    assert out.value < D("0.12") and out.warnings == []


def test_required_return_implausible_warning_unreachable_and_already_met():
    steep = make_input(
        age=55, retirement_age=57, lifespan_age=95, default_return="0.0", target="70000", asset="6000000"
    )
    out = solve_required_return(steep)
    assert out.status == "solved"
    assert out.value > D("0.12") and {"code": "RETURN_IMPLAUSIBLE"} in out.warnings

    hopeless = make_input(age=55, retirement_age=56, lifespan_age=110, target="500000", asset="1000")
    out = solve_required_return(hopeless)
    assert out.status == "unreachable" and out.reason == "cap_reached"
    assert out.closest_value > 0 and out.closest_unmet_real > 0 and out.confirm_input is None

    rich = make_input(age=40, retirement_age=60, lifespan_age=85, asset="900000000")
    out = solve_required_return(rich)
    assert out.status == "already_met" and out.override_value == D("-0.10")


# ── timeout ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "solver",
    [
        solve_retirement_age,
        solve_extra_monthly_savings,
        solve_income_increase,
        solve_max_sustainable_income,
        solve_required_return,
    ],
)
def test_budget_exhaustion_reports_unreachable_timeout(solver):
    base = _needs_help()
    ticks = {"n": 0}

    def stop_after_three() -> bool:
        ticks["n"] += 1
        return ticks["n"] > 3

    out = solver(base, should_stop=stop_after_three)
    assert out.status == "unreachable" and out.reason == "timeout"
    assert out.confirm_input is None or out.value is not None


def test_timeout_immediately_returns_no_value():
    out = solve_extra_monthly_savings(_needs_help(), should_stop=lambda: True)
    assert out.status == "unreachable" and out.reason == "timeout" and out.value is None and out.evaluations == 0


def test_dob_helper_roundtrip():
    assert dob_for_age(60).year == 1966
