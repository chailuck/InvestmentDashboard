from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import Field, field_validator, model_validator

from .base import (
    ExpenseCategory,
    ExpenseFrequency,
    ExpenseKind,
    FpRequest,
    FpResponse,
    Money,
    Name,
    Num,
    RealGrowth,
    clean_name,
)

Year = Annotated[int, Field(ge=1900, le=2200)]


class ExpenseInput(FpRequest):
    name: Name
    category: ExpenseCategory = "other"
    amount: Money
    kind: ExpenseKind
    start_year: Year
    end_year: Year | None = None
    frequency: ExpenseFrequency | None = None
    interval_years: Annotated[int, Field(ge=2, le=50)] | None = None
    real_growth_rate: RealGrowth = 0
    note: Annotated[str, Field(max_length=2000)] | None = None

    _clean = field_validator("name")(clean_name)

    @model_validator(mode="after")
    def _cross_field(self) -> "ExpenseInput":
        if self.kind == "one_time":
            if self.end_year is not None:
                raise ValueError("endYear must be null for a one_time expense")
            if self.frequency is not None or self.interval_years is not None:
                raise ValueError("frequency/intervalYears apply to recurring expenses only")
        else:
            if self.end_year is None:
                raise ValueError("endYear is required for a recurring expense")
            if self.end_year < self.start_year:
                raise ValueError("endYear must be >= startYear")
            if self.frequency is None:
                raise ValueError("frequency is required for a recurring expense")
            if self.frequency == "every_n_years":
                if self.interval_years is None:
                    raise ValueError("intervalYears is required when frequency is every_n_years")
            elif self.interval_years is not None:
                raise ValueError("intervalYears is only valid for frequency every_n_years")
        return self


class PlanExpenseInput(ExpenseInput):
    enabled: bool = True


class _ExpenseOutFields(FpResponse):
    id: uuid.UUID
    name: str
    category: str
    amount: Num
    kind: str
    start_year: int
    end_year: int | None
    frequency: str | None
    interval_years: int | None
    real_growth_rate: Num
    note: str | None
    created_at: datetime
    updated_at: datetime


class ExpenseTemplateOut(_ExpenseOutFields):
    pass


class ExpenseTemplateList(FpResponse):
    items: list[ExpenseTemplateOut]
    total: int
    limit: int
    offset: int


class PlanExpenseOut(_ExpenseOutFields):
    plan_id: uuid.UUID
    source_expense_id: uuid.UUID | None
    enabled: bool
    synced_at: datetime | None
    out_of_sync: bool = False


class FromTemplateIn(FpRequest):
    template_id: uuid.UUID


class ResyncIn(FpRequest):
    confirm: bool

    @field_validator("confirm")
    @classmethod
    def _must_confirm(cls, v: bool) -> bool:
        if v is not True:
            raise ValueError("confirm must be true")
        return v


class CopyFromPlanIn(FpRequest):
    source_plan_id: uuid.UUID
    expense_ids: Annotated[list[uuid.UUID], Field(max_length=100)] | None = None


class CopyFromPlanOut(FpResponse):
    created: int
    skipped: int
