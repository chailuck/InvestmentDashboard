"""Golden cases G1-G6 (design 4.6) with hand-computed Decimal expectations,
plus engine edge cases. Pure: no DB, no HTTP."""

from __future__ import annotations

from datetime import date
from decimal import Decimal as D

import pytest

from app.engine import (
    AssetIn,
    EngineError,
    EngineInput,
    ExpenseIn,
    IncomeStreamIn,
    LiabilityIn,
    age_on,
    blended_return,
    run_fast,
    run_projection,
)

from .factories import AS_OF, dob_for_age, make_input


# ── G1-G6 ─────────────────────────────────────────────────────────────────


def test_g1_zero_rates_required_capital_and_surplus():
    out = run_projection(make_input(age=58, retirement_age=60, lifespan_age=62))
    assert out.current_age == 58
    assert [y.net_cash_flow for y in out.years] == [D("0"), D("0"), D("-120000"), D("-120000")]
    assert [y.withdrawal for y in out.years[2:]] == [D("120000"), D("120000")]
    assert [y.phase for y in out.years] == ["accumulation", "accumulation", "retirement", "retirement"]
    s = out.summary
    assert s.ending_balance.nominal == D("760000.0000")
    assert s.required_capital.nominal == D("240000.0000")
    assert s.projected_at_retirement.nominal == D("1000000.0000")
    assert s.surplus.nominal == D("760000.0000")
    assert s.shortfall.nominal == D("0")
    assert s.funded_ratio == D("4.166667")
    assert s.meets_target is True and s.depletion_age is None


def test_g2_return_5pct_year_balances_and_required_capital():
    out = run_projection(make_input(age=60, retirement_age=60, lifespan_age=62, default_return="0.05"))
    # (1,000,000 - 120,000) * 1.05 = 924,000 ; (924,000 - 120,000) * 1.05 = 844,200
    assert [y.assets_end for y in out.years] == [D("924000.0000"), D("844200.0000")]
    # K = 120,000 + 120,000 / 1.05
    assert out.summary.required_capital.nominal == D("234285.7143")
    assert "ALREADY_RETIRED" not in [w["code"] for w in out.warnings]


def test_g3_inflation_indexed_draws_and_real_ending():
    out = run_projection(make_input(age=60, retirement_age=60, lifespan_age=63, inflation="0.03"))
    assert [y.withdrawal for y in out.years] == [D("120000.0000"), D("123600.0000"), D("127308.0000")]
    assert out.years[-1].assets_end == D("629092.0000")
    expected_real = (D("629092") / D("1.03") ** 3).quantize(D("0.0001"))
    assert out.years[-1].assets_end_real == expected_real
    assert out.summary.ending_balance.real == expected_real
    assert out.years[0].deflator == D("1.030000") and out.years[2].deflator == D("1.092727")


def test_g4_depletion_age_and_unmet_need():
    out = run_projection(make_input(age=60, retirement_age=60, lifespan_age=63, asset="200000"))
    assert [y.assets_end for y in out.years] == [D("80000.0000"), D("0"), D("0")]
    assert [y.unmet_need for y in out.years] == [D("0"), D("40000.0000"), D("120000.0000")]
    assert out.summary.depletion_age == 61
    assert out.summary.unmet_need_total.nominal == D("160000.0000")
    assert out.summary.meets_target is False


def test_g5_accumulation_then_retirement_with_savings_pool():
    inp = make_input(
        age=50,
        retirement_age=52,
        lifespan_age=54,
        default_return="0.10",
        living="6000",
        target="5000",
        asset="100000",
        asset_rate="0.10",
        income_streams=(IncomeStreamIn("job", D("10000")),),
    )
    out = run_projection(inp, include_items=True)
    # (assets_end, pool_end, withdrawal) per year, derived by hand
    assert [(y.assets_end, y.savings_pool_end, y.withdrawal) for y in out.years] == [
        (D("158000.0000"), D("48000.0000"), D("0")),
        (D("221800.0000"), D("100800.0000"), D("0")),
        (D("177980.0000"), D("44880.0000"), D("60000.0000")),
        (D("129778.0000"), D("0"), D("60000.0000")),
    ]
    # the asset itself: 110,000 -> 121,000 -> 133,100 -> 117,980*1.1 = 129,778
    assert [dict(y.by_item)["a1"] for y in out.years] == [
        D("110000.0000"), D("121000.0000"), D("133100.0000"), D("129778.0000")
    ]
    assert out.years[0].income == D("120000.0000") and out.years[0].living_expense == D("72000.0000")


def test_g6_zero_interest_liability_amortisation():
    inp = make_input(
        age=60,
        lifespan_age=62,
        target="0",
        liabilities=(LiabilityIn("loan", D("1200000"), D("0"), monthly_payment=D("10000")),),
    )
    out = run_projection(inp)
    assert out.years[0].liability_payment == D("120000.0000")
    assert out.years[0].liabilities_end == D("1080000.0000")
    assert out.years[1].liabilities_end == D("960000.0000")
    assert out.years[0].net_worth_end == out.years[0].assets_end - out.years[0].liabilities_end


# ── age ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("dob", "as_of", "expected"),
    [
        (date(1985, 4, 12), date(2026, 4, 12), 41),  # birthday today
        (date(1985, 4, 12), date(2026, 4, 11), 40),  # day before
        (date(2000, 2, 29), date(2026, 2, 28), 25),  # Feb 29, day before non-leap "birthday"
        (date(2000, 2, 29), date(2026, 3, 1), 26),  # reached on Mar 1
        (date(2000, 2, 29), date(2028, 2, 29), 28),  # real leap birthday
        (date(2026, 1, 1), date(2026, 1, 1), 0),  # DOB == as_of
    ],
)
def test_age_on(dob, as_of, expected):
    assert age_on(dob, as_of) == expected


# ── preconditions ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"date_of_birth": None}, "DOB_REQUIRED"),
        ({"date_of_birth": date(2030, 1, 1)}, "DOB_IN_FUTURE"),
        ({"lifespan_age": 59}, "HORIZON_INVALID"),  # already beyond lifespan (age 60)
        ({"lifespan_age": 60}, "HORIZON_INVALID"),  # age == lifespan
        ({"date_of_birth": date(1900, 1, 1), "lifespan_age": 120, "retirement_age": 100}, "HORIZON_INVALID"),  # N > 100
        ({"retirement_age": 62}, "HORIZON_INVALID"),  # retirement >= lifespan
    ],
)
def test_precondition_errors(changes, code):
    base = make_input()
    inp = EngineInput(**{**base.__dict__, **changes})
    with pytest.raises(EngineError) as exc:
        run_projection(inp)
    assert exc.value.code == code
    with pytest.raises(EngineError):
        run_fast(inp)


# ── edge cases ────────────────────────────────────────────────────────────


def test_already_retired_warning_only_when_retirement_before_current_age():
    out = run_projection(make_input(age=65, retirement_age=60, lifespan_age=67))
    assert {"code": "ALREADY_RETIRED"} in out.warnings
    assert all(y.phase == "retirement" for y in out.years)
    # required capital is anchored at year 1
    assert out.summary.required_capital.nominal == D("240000.0000")


def test_no_assets_warning_and_immediate_depletion():
    out = run_projection(make_input(age=60, asset=None, lifespan_age=62))
    assert {"code": "NO_ASSETS"} in out.warnings
    assert out.summary.depletion_age == 60
    assert out.summary.meets_target is False
    assert out.summary.funded_ratio == D("0")


def test_unfunded_but_no_deficit_has_no_ratio():
    # retirement income exceeds expenses -> required capital 0 -> funded ratio undefined
    inp = make_input(
        age=60,
        lifespan_age=62,
        target="1000",
        income_streams=(IncomeStreamIn("pension", D("5000"), end_mode="lifespan"),),
    )
    out = run_projection(inp)
    assert out.summary.required_capital.nominal == D("0")
    assert out.summary.funded_ratio is None
    assert out.summary.meets_target is True


def test_withdrawal_priority_and_illiquid_assets_are_never_drawn():
    inp = make_input(
        age=60,
        lifespan_age=62,
        target="10000",
        assets=(
            AssetIn("late", D("100000"), D("0"), is_liquid=True, withdrawal_priority=20),
            AssetIn("first", D("100000"), D("0"), is_liquid=True, withdrawal_priority=10),
            AssetIn("house", D("5000000"), D("0"), is_liquid=False, withdrawal_priority=1),
        ),
    )
    out = run_projection(inp, include_items=True)
    year1 = dict(out.years[0].by_item)
    assert year1["first"] == D("0") and year1["late"] == D("80000.0000")  # drawn by priority
    assert year1["house"] == D("5000000.0000")  # illiquid untouched
    assert out.years[1].unmet_need == D("40000.0000")  # 120,000 needed, only 80,000 liquid left
    assert out.summary.depletion_age == 61
    assert all(v >= 0 for y in out.years for _, v in y.by_item)  # never negative


def test_ties_in_priority_break_by_order_index():
    inp = make_input(
        age=60,
        lifespan_age=61,
        target="1000",
        assets=(
            AssetIn("b", D("50000"), D("0"), withdrawal_priority=5, order_index=2),
            AssetIn("a", D("50000"), D("0"), withdrawal_priority=5, order_index=1),
        ),
    )
    year = dict(run_projection(inp, include_items=True).years[0].by_item)
    assert year["a"] == D("38000.0000") and year["b"] == D("50000.0000")


@pytest.mark.parametrize("rate", ["-0.05", "0", "0.20"])
def test_return_rates_zero_negative_and_high(rate):
    out = run_projection(make_input(age=60, lifespan_age=62, default_return=rate))
    r = D(rate)
    expected = ((D("1000000") - 120000) * (1 + r) - 120000) * (1 + r)
    assert out.years[1].assets_end == expected.quantize(D("0.0001"))


def test_net_worth_includes_liabilities_and_liability_growth_warning():
    inp = make_input(
        age=60,
        lifespan_age=62,
        target="0",
        liabilities=(LiabilityIn("debt", D("100000"), D("0.12"), monthly_payment=D("500")),),
    )
    out = run_projection(inp)
    # interest 1,000/month > payment 500: balance grows
    assert out.years[0].liabilities_end > D("100000")
    assert {"code": "LIABILITY_GROWING", "planItemId": "debt"} in out.warnings
    assert out.years[0].net_worth_end == out.years[0].assets_end - out.years[0].liabilities_end
    assert out.summary.net_worth_now == D("900000.0000")


def test_annuity_payment_from_term_pays_the_loan_off():
    inp = make_input(
        age=60,
        lifespan_age=62,
        target="0",
        liabilities=(LiabilityIn("loan", D("100000"), D("0.12"), remaining_term_months=12),),
    )
    out = run_projection(inp)
    monthly_rate = D("0.01")
    payment = D("100000") * monthly_rate / (1 - (1 + monthly_rate) ** -12)  # closed form
    assert out.years[0].liabilities_end == D("0")
    assert abs(out.years[0].liability_payment - 12 * payment) < D("0.01")
    assert out.years[1].liability_payment == D("0")  # stops once repaid


def test_term_with_zero_interest_is_straight_line_and_payment_larger_than_balance():
    inp = make_input(
        age=60,
        lifespan_age=62,
        target="0",
        liabilities=(
            LiabilityIn("straight", D("12000"), D("0"), remaining_term_months=12),
            LiabilityIn("tiny", D("1000"), D("0"), monthly_payment=D("5000")),
        ),
    )
    out = run_projection(inp)
    assert out.years[0].liability_payment == D("13000.0000")  # 12,000 + 1,000 (never overpays)
    assert out.years[0].liabilities_end == D("0")


def test_liability_without_payment_or_term_accrues_interest_only():
    inp = make_input(
        age=60,
        lifespan_age=61,
        target="0",
        liabilities=(LiabilityIn("bullet", D("100000"), D("0.12")),),
    )
    out = run_projection(inp)
    assert out.years[0].liability_payment == D("0")
    assert D("112682") < out.years[0].liabilities_end < D("112683")  # 100,000 * 1.01^12


def test_liability_balance_is_capped():
    inp = make_input(
        age=30,
        retirement_age=60,
        lifespan_age=120,
        target="0",
        liabilities=(LiabilityIn("monster", D("900000000000"), D("1"), monthly_payment=None),),
    )
    out = run_projection(inp)
    assert max(y.liabilities_end for y in out.years) <= D("1e15")


# ── expense occurrence ────────────────────────────────────────────────────


def _future_by_year(*expenses: ExpenseIn, years: int = 12, **kw) -> dict[int, D]:
    inp = make_input(age=60, lifespan_age=60 + years, retirement_age=60, target="0", **kw)
    inp = EngineInput(**{**inp.__dict__, "expenses": tuple(expenses)})
    return {y.year: y.future_expense for y in run_projection(inp).years}


@pytest.mark.parametrize(
    ("expense", "expected"),
    [
        (ExpenseIn("e", D("100000"), "one_time", 2028), {2028: D("100000")}),
        (ExpenseIn("e", D("1000"), "recurring", 2027, 2029, "monthly"), {2027: D("12000"), 2028: D("12000"), 2029: D("12000")}),
        (ExpenseIn("e", D("2000"), "recurring", 2026, 2027, "quarterly"), {2026: D("8000"), 2027: D("8000")}),
        (ExpenseIn("e", D("5000"), "recurring", 2030, 2031, "annual"), {2030: D("5000"), 2031: D("5000")}),
        (
            ExpenseIn("e", D("50000"), "recurring", 2026, 2035, "every_n_years", 3),
            {2026: D("50000"), 2029: D("50000"), 2032: D("50000"), 2035: D("50000")},
        ),
        (ExpenseIn("past", D("999"), "one_time", 2020), {}),  # before as-of: ignored
        (ExpenseIn("running", D("100"), "recurring", 2020, 2027, "annual"), {2026: D("100"), 2027: D("100")}),
    ],
)
def test_expense_occurrence(expense, expected):
    got = {y: v for y, v in _future_by_year(expense).items() if v != 0}
    assert got == {y: v.quantize(D("0.0001")) for y, v in expected.items()}


def test_expense_real_growth_and_inflation_compound_from_as_of_year():
    expense = ExpenseIn("e", D("100000"), "one_time", 2028, real_growth_rate=D("0.10"))
    out = _future_by_year(expense, inflation="0.03")
    assert out[2028] == (D("100000") * D("1.03") ** 2 * D("1.10") ** 2).quantize(D("0.0001"))


def test_disabled_expense_is_simply_absent():  # the service filters; the engine sees none
    assert all(v == 0 for v in _future_by_year().values())


# ── income streams ────────────────────────────────────────────────────────


def _income_by_age(*streams: IncomeStreamIn, retirement_age: int = 55, **kw) -> dict[int, D]:
    inp = make_input(age=50, retirement_age=retirement_age, lifespan_age=60, target="0", asset=None, **kw)
    inp = EngineInput(**{**inp.__dict__, "income_streams": tuple(streams)})
    return {y.age: y.income for y in run_projection(inp).years}


def test_stream_windows_by_end_mode():
    one = D("1000")
    got = _income_by_age(
        IncomeStreamIn("salary", one, end_mode="retirement"),
        IncomeStreamIn("window", one, start_age=52, end_mode="age", end_age=54),
        IncomeStreamIn("pension", one, start_age=58, end_mode="lifespan"),
    )
    assert got[50] == D("12000") and got[51] == D("12000") and got[54] == D("12000")  # salary only
    assert got[52] == D("24000") and got[53] == D("24000")  # salary + window [52, 54)
    assert got[55] == D("0") and got[57] == D("0")  # retired, pension not started
    assert got[58] == D("12000") and got[59] == D("12000")


def test_stream_real_growth_and_inflation():
    got = _income_by_age(IncomeStreamIn("s", D("1000"), real_growth_rate=D("0.02")), inflation="0.03")
    assert got[52] == (D("12000") * D("1.03") ** 2 * D("1.02") ** 2).quantize(D("0.0001"))


# ── levers on the input + apply_overrides lives in test_overrides ─────────


def test_extra_savings_income_and_return_shift_levers():
    base = make_input(age=50, retirement_age=52, lifespan_age=54, living="0", target="0", asset="0")
    with_savings = EngineInput(**{**base.__dict__, "extra_monthly_savings": D("1000")})
    out = run_projection(with_savings)
    assert out.years[0].savings_pool_end == D("12000.0000")  # deposited at year end
    assert out.years[1].savings_pool_end == D("24000.0000")
    assert out.years[2].savings_pool_end == D("24000.0000")  # retired -> no more deposits

    with_income = EngineInput(**{**base.__dict__, "extra_monthly_income": D("1000")})
    assert run_projection(with_income).years[0].income == D("12000.0000")

    shifted = EngineInput(**{**base.__dict__, "return_shift": D("0.05")})
    assert blended_return(shifted) == D("0.05")


# ── structure ─────────────────────────────────────────────────────────────


def test_fast_result_matches_full_projection():
    inp = make_input(age=60, lifespan_age=63, asset="200000")
    full = run_projection(inp)
    fast = run_fast(inp)
    assert fast.feasible is full.summary.meets_target
    assert fast.depletion_age == full.summary.depletion_age
    assert fast.unmet_nominal.quantize(D("0.0001")) == full.summary.unmet_need_total.nominal


def test_summary_real_values_use_the_retirement_deflator():
    out = run_projection(make_input(age=58, retirement_age=60, lifespan_age=62, inflation="0.03"))
    s = out.summary
    assert s.projected_at_retirement.real == (s.projected_at_retirement.nominal / D("1.03") ** 2).quantize(D("0.0001"))
    assert s.required_capital.real == (s.required_capital.nominal / D("1.03") ** 2).quantize(D("0.0001"))


def test_blended_return_is_balance_weighted_over_liquid_assets():
    inp = make_input(
        assets=(
            AssetIn("x", D("300000"), D("0.10")),
            AssetIn("y", D("100000"), D("0.02")),
            AssetIn("home", D("9000000"), D("0.50"), is_liquid=False),  # ignored
        ),
        default_return="0.05",
    )
    assert blended_return(inp) == D("0.08")
    assert blended_return(make_input(asset=None, default_return="0.05")) == D("0.05")
    assert run_projection(inp).summary.blended_return_rate == D("0.080000")
