from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator

from .base import FpRequest, FpResponse, Money, Name, Num, clean_name

ExpenseMode = Literal["ratio", "amount"]
_Inflation = Annotated[Decimal, Field(ge=Decimal("-0.05"), le=Decimal("0.30"))]
_DefaultReturn = Annotated[Decimal, Field(ge=Decimal("-0.5"), le=Decimal("1.0"))]
_Ratio = Annotated[Decimal, Field(ge=0, le=5)]


class PlanInput(FpRequest):
    name: Name
    description: Annotated[str, Field(max_length=5000)] | None = None
    retirement_age: Annotated[int, Field(ge=18, le=100)]
    lifespan_age: Annotated[int, Field(ge=30, le=120)]
    inflation_rate: _Inflation = Decimal("0.03")
    default_return_rate: _DefaultReturn = Decimal("0.05")
    current_living_expense_monthly: Money = Decimal(0)
    retirement_expense_mode: ExpenseMode = "ratio"
    retirement_expense_ratio: _Ratio = Decimal("0.70")
    retirement_expense_amount_monthly: Money | None = None
    target_monthly_income: Money | None = None

    _clean = field_validator("name")(clean_name)

    @model_validator(mode="after")
    def _lifespan_gt_retirement(self) -> "PlanInput":
        if self.lifespan_age <= self.retirement_age:
            raise ValueError("lifespanAge must be greater than retirementAge")
        return self


class PlanUpdate(PlanInput):
    row_version: Annotated[int, Field(ge=1)]


class PlanCounts(FpResponse):
    items: int
    streams: int
    expenses: int
    scenarios: int


class TypeRuleBrief(FpResponse):
    item_type_id: uuid.UUID
    label: str
    included: bool


class TypeRuleOut(TypeRuleBrief):
    slug: str
    counts_as_property: bool


class PlanSummary(FpResponse):
    id: uuid.UUID
    name: str
    description: str | None
    retirement_age: int
    lifespan_age: int
    row_version: int
    tracking_set_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class PlanList(FpResponse):
    items: list[PlanSummary]
    total: int
    limit: int
    offset: int


class PlanDetail(FpResponse):
    id: uuid.UUID
    name: str
    description: str | None
    retirement_age: int
    lifespan_age: int
    inflation_rate: Num
    default_return_rate: Num
    current_living_expense_monthly: Num
    retirement_expense_mode: str
    retirement_expense_ratio: Num
    retirement_expense_amount_monthly: Num | None
    target_monthly_income: Num | None
    row_version: int
    tracking_set_id: uuid.UUID | None
    effective_target_monthly_income: Num
    counts: PlanCounts
    type_rules: list[TypeRuleBrief]
    created_at: datetime
    updated_at: datetime


class CopyPlanIn(FpRequest):
    name: Name | None = None
    include_scenarios: bool = True

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str | None) -> str | None:
        return clean_name(v) if v is not None else None


class TypeRuleIn(FpRequest):
    item_type_id: uuid.UUID
    included: bool


class TypeRulesPut(FpRequest):
    rules: Annotated[list[TypeRuleIn], Field(max_length=100)]
