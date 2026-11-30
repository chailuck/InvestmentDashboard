"""apply_overrides (design section 6): order, semantics, immutability."""

from __future__ import annotations

import random
from decimal import Decimal as D

import pytest

from app.engine import (
    AssetIn,
    EngineOverrides,
    IncomeStreamIn,
    LiabilityIn,
    apply_overrides,
    referenced_item_ids,
    run_projection,
)

from .factories import make_input


def _base():
    return make_input(
        age=50,
        retirement_age=60,
        lifespan_age=90,
        inflation="0.02",
        default_return="0.05",
        living="50000",
        target="35000",
        assets=(
            AssetIn("cash", D("500000"), D("0.01"), withdrawal_priority=1),
            AssetIn("fund", D("2000000"), None, withdrawal_priority=2),
            AssetIn("home", D("4000000"), D("0.03"), is_liquid=False),
        ),
        liabilities=(
            LiabilityIn("mortgage", D("1000000"), D("0.04"), monthly_payment=D("9000")),
            LiabilityIn("car", D("200000"), D("0.00"), remaining_term_months=20),
        ),
        income_streams=(
            IncomeStreamIn("salary", D("80000"), end_mode="retirement"),
            IncomeStreamIn("rent", D("5000"), start_age=50, end_mode="lifespan"),
        ),
    )


def test_apply_overrides_never_mutates_the_base_and_returns_a_new_object():
    base = _base()
    snapshot = hash(base)
    ov = EngineOverrides(
        retirement_age=57,
        living_expense_reduction_percent=D("0.1"),
        income_increase_percent=D("0.05"),
        debt_paydown_lump_sum=(("mortgage", D("100000")),),
        return_shift=D("0.01"),
    )
    new, warnings = apply_overrides(base, ov)
    assert new is not base and new != base and warnings == []
    assert hash(base) == snapshot and base == _base()  # untouched


def test_empty_overrides_is_identity():
    base = _base()
    new, warnings = apply_overrides(base, EngineOverrides())
    assert new == base and warnings == []


def test_each_override_field_is_applied():
    base = _base()
    ov = EngineOverrides(
        retirement_age=57,
        extra_monthly_savings=D("1000"),
        income_increase_monthly=D("2000"),
        living_expense_reduction_percent=D("0.10"),
        extra_monthly_debt_payment=(("mortgage", D("500")),),
        target_reduction_percent=D("0.20"),
        default_return_rate=D("0.06"),
        item_returns=(("cash", D("0.02")),),
        return_shift=D("0.01"),
    )
    new, _ = apply_overrides(base, ov)
    assert new.retirement_age == 57
    assert new.extra_monthly_savings == D("1000") and new.extra_monthly_income == D("2000")
    assert new.current_living_expense_monthly == D("45000.0")
    assert {x.id: x.extra_monthly_payment for x in new.liabilities}["mortgage"] == D("500")
    assert new.target_monthly_income == D("28000.00")
    assert new.default_return_rate == D("0.06") and new.return_shift == D("0.01")
    assert {a.id: a.return_rate for a in new.assets}["cash"] == D("0.02")


def test_income_percent_only_touches_retirement_ending_streams():
    new, _ = apply_overrides(_base(), EngineOverrides(income_increase_percent=D("0.10")))
    amounts = {s.id: s.amount_monthly for s in new.income_streams}
    assert amounts["salary"] == D("88000.00") and amounts["rent"] == D("5000")


def test_explicit_target_wins_over_percent():
    new, _ = apply_overrides(
        _base(), EngineOverrides(target_monthly_income=D("20000"), target_reduction_percent=D("0.5"))
    )
    assert new.target_monthly_income == D("20000")


def test_debt_lump_sum_reduces_liability_and_draws_liquid_assets_by_priority():
    new, warnings = apply_overrides(
        _base(), EngineOverrides(debt_paydown_lump_sum=(("mortgage", D("700000")),))
    )
    assets = {a.id: a.balance for a in new.assets}
    liabs = {x.id: x.balance for x in new.liabilities}
    assert warnings == []
    assert liabs["mortgage"] == D("300000")
    assert assets["cash"] == D("0")  # priority 1 drained first (500,000)
    assert assets["fund"] == D("1800000")  # remaining 200,000 from priority 2
    assert assets["home"] == D("4000000")  # illiquid untouched


def test_debt_lump_sum_is_capped_by_balance_and_by_available_liquid_assets():
    new, _ = apply_overrides(_base(), EngineOverrides(debt_paydown_lump_sum=(("car", D("999999999")),)))
    assert {x.id: x.balance for x in new.liabilities}["car"] == D("0")
    assets = {a.id: a.balance for a in new.assets}
    assert assets["cash"] == D("300000") and assets["fund"] == D("2000000")  # only 200,000 was needed

    poor = make_input(asset="1000", liabilities=(LiabilityIn("d", D("50000"), D("0")),))
    new, _ = apply_overrides(poor, EngineOverrides(debt_paydown_lump_sum=(("d", D("40000")),)))
    assert new.liabilities[0].balance == D("49000")  # only 1,000 of cash was available
    assert new.assets[0].balance == D("0")


def test_unknown_item_ids_are_ignored_with_a_warning_each():
    ov = EngineOverrides(
        debt_paydown_lump_sum=(("ghost-1", D("1")),),
        extra_monthly_debt_payment=(("ghost-2", D("1")),),
        item_returns=(("ghost-3", D("0.1")),),
    )
    new, warnings = apply_overrides(_base(), ov)
    assert new == _base()
    assert sorted(w["planItemId"] for w in warnings) == ["ghost-1", "ghost-2", "ghost-3"]
    assert {w["code"] for w in warnings} == {"SCENARIO_ITEM_MISSING"}
    assert referenced_item_ids(ov) == {"ghost-1", "ghost-2", "ghost-3"}


def test_scenario_changes_the_projection_but_not_the_base_run():
    base = _base()
    before = run_projection(base).summary
    new, _ = apply_overrides(base, EngineOverrides(retirement_age=62, extra_monthly_savings=D("20000")))
    assert run_projection(new).summary.projected_at_retirement.nominal > before.projected_at_retirement.nominal
    assert run_projection(base).summary == before


def test_property_net_worth_is_monotone_in_return_shift_and_savings():
    rng = random.Random(7)
    for _ in range(25):
        base = make_input(
            age=rng.randint(30, 55),
            retirement_age=rng.randint(56, 65),
            lifespan_age=rng.randint(80, 95),
            inflation=str(rng.choice(["0", "0.02", "0.04"])),
            default_return=str(rng.choice(["0", "0.03", "0.06"])),
            living=str(rng.randint(0, 60000)),
            target=str(rng.randint(10000, 60000)),
            asset=str(rng.randint(100000, 5000000)),
        )
        ends = []
        for shift in ("-0.02", "0", "0.02", "0.05"):
            new, _ = apply_overrides(base, EngineOverrides(return_shift=D(shift)))
            ends.append(run_projection(new).years[-1].net_worth_end)
        assert ends == sorted(ends)

        more = []
        for savings in ("0", "1000", "5000"):
            new, _ = apply_overrides(base, EngineOverrides(extra_monthly_savings=D(savings)))
            more.append(run_projection(new).years[-1].net_worth_end)
        assert more == sorted(more)


@pytest.mark.parametrize("pct", ["0", "0.5", "0.9"])
def test_living_expense_reduction_lowers_pre_retirement_spend(pct):
    new, _ = apply_overrides(_base(), EngineOverrides(living_expense_reduction_percent=D(pct)))
    first = run_projection(new).years[0].living_expense
    assert first == (D("50000") * 12 * (1 - D(pct))).quantize(D("0.0001"))
