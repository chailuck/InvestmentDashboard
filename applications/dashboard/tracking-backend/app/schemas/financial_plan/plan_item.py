from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator

from .base import FpRequest, FpResponse, InterestRate, Money, Name, Num, ReturnRate, clean_name


class PlanItemInput(FpRequest):
    kind: Literal["asset", "liability"]
    name: Name
    amount: Money = 0
    return_rate: ReturnRate | None = None
    interest_rate: InterestRate | None = None
    monthly_payment: Money | None = None
    remaining_term_months: Annotated[int, Field(ge=1, le=1200)] | None = None
    is_liquid: bool = True
    withdrawal_priority: Annotated[int, Field(ge=0, le=32767)] = 100
    item_type_id: uuid.UUID | None = None
    include_override: bool | None = None

    _clean = field_validator("name")(clean_name)

    @model_validator(mode="after")
    def _kind_fields(self) -> "PlanItemInput":
        if self.kind == "asset":
            if (
                self.interest_rate is not None
                or self.monthly_payment is not None
                or self.remaining_term_months is not None
            ):
                raise ValueError("interestRate/monthlyPayment/remainingTermMonths apply to liabilities only")
        elif self.return_rate is not None:
            raise ValueError("returnRate applies to assets only")
        return self


class ItemTypeBrief(FpResponse):
    id: uuid.UUID
    label: str


class PlanItemOut(FpResponse):
    id: uuid.UUID
    plan_id: uuid.UUID
    kind: str
    name: str
    source: str
    tracking_item_id: uuid.UUID | None
    item_type_id: uuid.UUID | None
    item_type: ItemTypeBrief | None
    amount: Num
    is_frozen: bool
    frozen_as_of: str | None
    return_rate: Num | None
    interest_rate: Num | None
    monthly_payment: Num | None
    remaining_term_months: int | None
    is_liquid: bool
    withdrawal_priority: int
    include_override: bool | None
    order_index: int
    effective_amount: Num
    as_of: str | None
    value_source: Literal["manual", "live", "frozen", "cache"]
    link_broken: bool
    included: bool
    created_at: datetime
    updated_at: datetime


class ImportTrackingSetIn(FpRequest):
    tracking_set_id: uuid.UUID
    mode: Literal["live", "frozen"] = "live"
    skip_existing: bool = True


class ImportTrackingSetOut(FpResponse):
    created: int
    skipped: int
    items: list[PlanItemOut]


class RefreshOut(FpResponse):
    updated: int
