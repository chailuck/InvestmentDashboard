from __future__ import annotations

import uuid
from datetime import date
from typing import Any, Literal

from pydantic import field_validator

from .base import FpRequest, FpResponse, Name, Num, clean_name
from .projection import SummaryOut

Lever = Literal[
    "retirement_age",
    "extra_monthly_savings",
    "income_increase",
    "max_sustainable_income",
    "required_return",
]


class SolveParams(FpRequest):
    as_of_date: date | None = None


class SaveAsScenario(FpRequest):
    name: Name

    _clean = field_validator("name")(clean_name)


class SolveRequest(FpRequest):
    lever: Lever
    base_scenario_id: uuid.UUID | None = None
    params: SolveParams | None = None
    save_as_scenario: SaveAsScenario | None = None


class ClosestOut(FpResponse):
    value: Num
    unmet_need_real: Num


class SolveResult(FpResponse):
    lever: str
    status: Literal["solved", "already_met", "unreachable"]
    value: Num | None
    unit: str
    baseline_value: Num | None
    iterations: int
    evaluations: int
    tolerance: Num
    reason: str | None
    target_reduction: Num | None = None
    confirmed_summary: SummaryOut | None
    closest: ClosestOut | None
    warnings: list[dict[str, Any]]
    saved_scenario_id: uuid.UUID | None
