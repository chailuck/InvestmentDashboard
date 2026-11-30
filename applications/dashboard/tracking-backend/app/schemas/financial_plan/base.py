"""Shared building blocks for the Personal Financial Plan schemas (ADR-028).

* Requests: camelCase aliases, ``extra="forbid"`` (unknown keys -> 422).
* Responses: camelCase via :class:`CamelModel`.
* Money / rate fields are parsed as ``Decimal`` (exact) and emitted as JSON
  NUMBERS (``Num``) - the design contract shows numeric JSON values. The
  engine itself never sees a float; the float conversion happens only at the
  JSON boundary.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Literal

from pydantic import ConfigDict, Field, PlainSerializer
from pydantic.alias_generators import to_camel

from app.schemas.common import CamelModel, CamelRequestModel


class FpRequest(CamelRequestModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")


FpResponse = CamelModel

# JSON-number serialiser for Decimal output fields.
Num = Annotated[Decimal, PlainSerializer(float, return_type=float, when_used="json")]

MAX_MONEY = Decimal("1000000000000")  # 1e12 - mirrors the DB CHECKs

# Input types (validated ranges mirror the DB CHECKs - defence in depth).
# They also serialise as JSON numbers so a stored / echoed override set (see
# ``Overrides.to_storage``) uses numbers, not strings.
_AS_NUMBER = PlainSerializer(float, return_type=float, when_used="json")
Money = Annotated[Decimal, Field(ge=0, le=MAX_MONEY), _AS_NUMBER]
RealGrowth = Annotated[Decimal, Field(ge=Decimal("-0.5"), le=Decimal("0.5")), _AS_NUMBER]
ReturnRate = Annotated[Decimal, Field(ge=Decimal("-0.5"), le=Decimal("1.0")), _AS_NUMBER]
InterestRate = Annotated[Decimal, Field(ge=0, le=1), _AS_NUMBER]
Name = Annotated[str, Field(min_length=1, max_length=255)]

ExpenseKind = Literal["one_time", "recurring"]
ExpenseCategory = Literal["education", "housing", "health", "travel", "family", "vehicle", "other"]
ExpenseFrequency = Literal["monthly", "quarterly", "annual", "every_n_years"]


def clean_name(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError("name must not be blank")
    return stripped
