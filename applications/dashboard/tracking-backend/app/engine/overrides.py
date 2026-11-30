"""Scenario override application (design section 6) - pure.

``apply_overrides`` NEVER mutates its input (frozen dataclasses +
``dataclasses.replace``) and applies in the documented deterministic order:

    retirementAge -> cashFlow (expense reduction, income, debt lump sum,
    debt payments, savings) -> retirementIncome -> investmentReturn

Unknown ``planItemId`` references (e.g. an item deleted after the scenario
was saved) are IGNORED and reported as ``SCENARIO_ITEM_MISSING`` warnings -
never an error. The service filters out ids that exist in the plan but are
merely excluded from the run.
"""

from __future__ import annotations

from dataclasses import replace

from .models import ONE, ZERO, EngineInput, EngineOverrides


def _missing(item_id: str) -> dict:
    return {"code": "SCENARIO_ITEM_MISSING", "planItemId": item_id}


def apply_overrides(base: EngineInput, overrides: EngineOverrides) -> tuple[EngineInput, list[dict]]:
    warnings: list[dict] = []
    inp = base

    # 1. retirement age
    if overrides.retirement_age is not None:
        inp = replace(inp, retirement_age=overrides.retirement_age)

    # 2. cash flow ------------------------------------------------------------
    if overrides.living_expense_reduction_percent:
        inp = replace(
            inp,
            current_living_expense_monthly=inp.current_living_expense_monthly
            * (ONE - overrides.living_expense_reduction_percent),
        )

    if overrides.income_increase_percent is not None:
        factor = ONE + overrides.income_increase_percent
        inp = replace(
            inp,
            income_streams=tuple(
                replace(s, amount_monthly=s.amount_monthly * factor) if s.end_mode == "retirement" else s
                for s in inp.income_streams
            ),
        )
    if overrides.income_increase_monthly:
        inp = replace(inp, extra_monthly_income=inp.extra_monthly_income + overrides.income_increase_monthly)

    if overrides.debt_paydown_lump_sum:
        assets = list(inp.assets)
        liabilities = list(inp.liabilities)
        liab_pos = {x.id: n for n, x in enumerate(liabilities)}
        for item_id, amount in overrides.debt_paydown_lump_sum:
            pos = liab_pos.get(item_id)
            if pos is None:
                warnings.append(_missing(item_id))
                continue
            wanted = min(amount, liabilities[pos].balance)
            order = sorted(
                (n for n, a in enumerate(assets) if a.is_liquid),
                key=lambda n: (assets[n].withdrawal_priority, assets[n].order_index),
            )
            paid = ZERO
            for n in order:
                if paid >= wanted:
                    break
                take = min(wanted - paid, assets[n].balance)
                if take > 0:
                    assets[n] = replace(assets[n], balance=assets[n].balance - take)
                    paid += take
            if paid > 0:
                liabilities[pos] = replace(liabilities[pos], balance=liabilities[pos].balance - paid)
        inp = replace(inp, assets=tuple(assets), liabilities=tuple(liabilities))

    if overrides.extra_monthly_debt_payment:
        liabilities = list(inp.liabilities)
        liab_pos = {x.id: n for n, x in enumerate(liabilities)}
        for item_id, amount in overrides.extra_monthly_debt_payment:
            pos = liab_pos.get(item_id)
            if pos is None:
                warnings.append(_missing(item_id))
                continue
            liabilities[pos] = replace(
                liabilities[pos], extra_monthly_payment=liabilities[pos].extra_monthly_payment + amount
            )
        inp = replace(inp, liabilities=tuple(liabilities))

    if overrides.extra_monthly_savings:
        inp = replace(inp, extra_monthly_savings=inp.extra_monthly_savings + overrides.extra_monthly_savings)

    # 3. retirement income ------------------------------------------------------
    if overrides.target_monthly_income is not None:
        inp = replace(inp, target_monthly_income=overrides.target_monthly_income)
    elif overrides.target_reduction_percent is not None:
        inp = replace(
            inp, target_monthly_income=inp.target_monthly_income * (ONE - overrides.target_reduction_percent)
        )

    # 4. investment return ----------------------------------------------------
    if overrides.default_return_rate is not None:
        inp = replace(inp, default_return_rate=overrides.default_return_rate)
    if overrides.item_returns:
        assets = list(inp.assets)
        pos_by_id = {a.id: n for n, a in enumerate(assets)}
        for item_id, rate in overrides.item_returns:
            pos = pos_by_id.get(item_id)
            if pos is None:
                warnings.append(_missing(item_id))
                continue
            assets[pos] = replace(assets[pos], return_rate=rate)
        inp = replace(inp, assets=tuple(assets))
    if overrides.return_shift:
        inp = replace(inp, return_shift=inp.return_shift + overrides.return_shift)

    return inp, warnings


def referenced_item_ids(overrides: EngineOverrides) -> set[str]:
    return {
        *(i for i, _ in overrides.debt_paydown_lump_sum),
        *(i for i, _ in overrides.extra_monthly_debt_payment),
        *(i for i, _ in overrides.item_returns),
    }


__all__ = ["apply_overrides", "referenced_item_ids"]
