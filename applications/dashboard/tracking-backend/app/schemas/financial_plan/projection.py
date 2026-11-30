from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Any

from pydantic import Field, field_validator

from .base import FpRequest, FpResponse, Num
from .overrides import Overrides


class ProjectionRequest(FpRequest):
    overrides: Overrides | None = None
    scenario_id: uuid.UUID | None = None
    as_of_date: date | None = None


class NominalRealOut(FpResponse):
    nominal: Num
    real: Num


class SummaryOut(FpResponse):
    meets_target: bool
    depletion_age: int | None
    effective_target_monthly_income_today: Num
    required_capital: NominalRealOut
    projected_at_retirement: NominalRealOut
    funded_ratio: Num | None
    shortfall: NominalRealOut
    surplus: NominalRealOut
    ending_balance: NominalRealOut
    blended_return_rate: Num
    net_worth_now: Num
    unmet_need_total: NominalRealOut


class ItemBalanceOut(FpResponse):
    plan_item_id: uuid.UUID
    end_nominal: Num


class YearOut(FpResponse):
    year: int
    age: int
    phase: str
    income_nominal: Num
    living_expense_nominal: Num
    future_expense_nominal: Num
    liability_payment_nominal: Num
    net_cash_flow_nominal: Num
    withdrawal_nominal: Num
    unmet_need_nominal: Num
    assets_end_nominal: Num
    liabilities_end_nominal: Num
    net_worth_end_nominal: Num
    deflator: Num
    assets_end_real: Num
    net_worth_end_real: Num
    # Only present for ?detail=items (omitted otherwise - see exclude_unset)
    savings_pool_end_nominal: Num | None = None
    by_item: list[ItemBalanceOut] | None = None


class AsOfByItemOut(FpResponse):
    plan_item_id: uuid.UUID
    as_of: str | None
    value_source: str


class InputsEchoOut(FpResponse):
    included_items: int
    excluded_items: int
    as_of_by_item: list[AsOfByItemOut]


class ProjectionResult(FpResponse):
    plan_id: uuid.UUID
    scenario_id: uuid.UUID | None
    as_of_date: date
    current_age: int
    retirement_age: int
    lifespan_age: int
    inflation_rate: Num
    summary: SummaryOut
    years: list[YearOut]
    warnings: list[dict[str, Any]]
    inputs_echo: InputsEchoOut


# ── compare ────────────────────────────────────────────────────────────────


class CompareRequest(FpRequest):
    include_base: bool = True
    scenario_ids: Annotated[list[uuid.UUID], Field(max_length=5)] = Field(default_factory=list)
    as_of_date: date | None = None

    @field_validator("scenario_ids")
    @classmethod
    def _distinct(cls, v: list[uuid.UUID]) -> list[uuid.UUID]:
        if len(set(v)) != len(v):
            raise ValueError("scenarioIds must be distinct")
        return v


class CompareYearOut(FpResponse):
    year: int
    age: int
    assets_end_real: Num
    assets_end_nominal: Num
    net_worth_end_real: Num


class CompareRunOut(FpResponse):
    label: str
    scenario_id: uuid.UUID | None
    summary: SummaryOut
    years: list[CompareYearOut]


class VsBaseOut(FpResponse):
    retirement_age: int
    depletion_age_delta: int | None
    funded_ratio_delta: Num | None
    shortfall_real_delta: Num
    required_capital_real_delta: Num
    ending_balance_real_delta: Num


class CompareDeltaOut(FpResponse):
    scenario_id: uuid.UUID
    vs_base: VsBaseOut


class CompareResult(FpResponse):
    as_of_date: date
    runs: list[CompareRunOut]
    deltas: list[CompareDeltaOut]
