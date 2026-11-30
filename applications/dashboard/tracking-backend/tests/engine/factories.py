"""Builders for engine unit tests (pure - no DB, no HTTP)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal as D

from app.engine import AssetIn, EngineInput

AS_OF = date(2026, 1, 1)


def dob_for_age(age: int, as_of: date = AS_OF) -> date:
    """A DOB that makes the person exactly ``age`` on ``as_of``."""
    return date(as_of.year - age, as_of.month, as_of.day)


def make_input(
    *,
    age: int = 60,
    retirement_age: int = 60,
    lifespan_age: int = 62,
    inflation: str = "0",
    default_return: str = "0",
    living: str = "0",
    target: str = "10000",
    asset: str | None = "1000000",
    asset_rate: str | None = None,
    **overrides,
) -> EngineInput:
    assets = overrides.pop("assets", None)
    if assets is None:
        assets = (
            (AssetIn("a1", D(asset), D(asset_rate) if asset_rate is not None else None),)
            if asset is not None
            else ()
        )
    params = dict(
        as_of=AS_OF,
        date_of_birth=dob_for_age(age),
        retirement_age=retirement_age,
        lifespan_age=lifespan_age,
        inflation_rate=D(inflation),
        default_return_rate=D(default_return),
        current_living_expense_monthly=D(living),
        target_monthly_income=D(target),
        assets=tuple(assets),
    )
    params.update(overrides)
    return EngineInput(**params)
