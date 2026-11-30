from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator

from .base import FpRequest, FpResponse, Money, Name, Num, RealGrowth, clean_name

_Age = Annotated[int, Field(ge=0, le=120)]


class IncomeStreamInput(FpRequest):
    name: Name
    amount_monthly: Money
    start_age: _Age | None = None
    end_mode: Literal["retirement", "age", "lifespan"] = "retirement"
    end_age: _Age | None = None
    real_growth_rate: RealGrowth = 0

    _clean = field_validator("name")(clean_name)

    @model_validator(mode="after")
    def _end_rules(self) -> "IncomeStreamInput":
        if self.end_mode == "age":
            if self.end_age is None:
                raise ValueError("endAge is required when endMode is 'age'")
            if self.start_age is not None and self.end_age <= self.start_age:
                raise ValueError("endAge must be greater than startAge")
        elif self.end_age is not None:
            raise ValueError("endAge is only valid when endMode is 'age'")
        return self


class IncomeStreamOut(FpResponse):
    id: uuid.UUID
    plan_id: uuid.UUID
    name: str
    amount_monthly: Num
    start_age: int | None
    end_mode: str
    end_age: int | None
    real_growth_rate: Num
    order_index: int
    created_at: datetime
    updated_at: datetime
