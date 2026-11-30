"""Scenario override model (design section 6, schemaVersion 1).

Structural rules (types, ranges, array caps, size cap, unknown keys, unknown
schemaVersion) are enforced here and yield FastAPI 422. Cross-field /
referential rules (mutually exclusive pairs, item ids belonging to the plan,
retirementAge < lifespanAge) are business rules enforced by the scenario
service and yield 400.
"""

from __future__ import annotations

import json
import uuid
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from .base import _AS_NUMBER, FpRequest, Money, ReturnRate

MAX_OVERRIDES_JSON_BYTES = 16 * 1024
MAX_LIST_ENTRIES = 50

_Percent = Annotated[Decimal, Field(ge=0, le=1), _AS_NUMBER]
_ReductionPercent = Annotated[Decimal, Field(ge=0, le=Decimal("0.9")), _AS_NUMBER]
_Shift = Annotated[Decimal, Field(ge=Decimal("-0.10"), le=Decimal("0.25")), _AS_NUMBER]


class DebtLumpSum(FpRequest):
    plan_item_id: uuid.UUID
    amount: Money


class ExtraDebtPayment(FpRequest):
    plan_item_id: uuid.UUID
    amount: Money


class ItemReturn(FpRequest):
    plan_item_id: uuid.UUID
    return_rate: ReturnRate


class CashFlowOverrides(FpRequest):
    extra_monthly_savings: Money | None = None
    income_increase_monthly: Money | None = None
    income_increase_percent: _Percent | None = None
    living_expense_reduction_percent: _ReductionPercent | None = None
    debt_paydown_lump_sum: Annotated[list[DebtLumpSum], Field(max_length=MAX_LIST_ENTRIES)] | None = None
    extra_monthly_debt_payment: Annotated[list[ExtraDebtPayment], Field(max_length=MAX_LIST_ENTRIES)] | None = None


class RetirementIncomeOverrides(FpRequest):
    target_monthly_income: Money | None = None
    target_reduction_percent: _Percent | None = None


class InvestmentReturnOverrides(FpRequest):
    return_shift: _Shift | None = None
    default_return_rate: ReturnRate | None = None
    item_returns: Annotated[list[ItemReturn], Field(max_length=MAX_LIST_ENTRIES)] | None = None


class Overrides(FpRequest):
    schema_version: Literal[1] = 1
    retirement_age: Annotated[int, Field(ge=18, le=119)] | None = None
    cash_flow: CashFlowOverrides | None = None
    retirement_income: RetirementIncomeOverrides | None = None
    investment_return: InvestmentReturnOverrides | None = None

    @model_validator(mode="after")
    def _size_cap(self) -> "Overrides":
        size = len(json.dumps(self.to_storage(), separators=(",", ":")).encode("utf-8"))
        if size > MAX_OVERRIDES_JSON_BYTES:
            raise ValueError(f"overrides exceed the {MAX_OVERRIDES_JSON_BYTES // 1024} KB limit")
        return self

    def to_storage(self) -> dict[str, Any]:
        """JSON-safe camelCase dict (None keys dropped) for the JSONB column."""
        return self.model_dump(mode="json", by_alias=True, exclude_none=True)


__all__ = [
    "CashFlowOverrides",
    "DebtLumpSum",
    "ExtraDebtPayment",
    "InvestmentReturnOverrides",
    "ItemReturn",
    "Overrides",
    "RetirementIncomeOverrides",
]
