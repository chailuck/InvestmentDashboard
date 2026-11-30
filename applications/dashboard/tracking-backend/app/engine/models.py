"""Value objects for the pure projection engine (ADR-028).

Everything here is a frozen dataclass of ``Decimal`` / ``int`` / ``str`` /
``date`` - no floats, no ORM, no ``app.*`` imports. Identifiers are opaque
strings (the service passes ``str(uuid)``).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

ZERO = Decimal(0)
ONE = Decimal(1)


class EngineError(Exception):
    """A precondition failure the caller maps to HTTP 422
    ``{"detail": {"code", "message"}}`` (DOB_REQUIRED, DOB_IN_FUTURE,
    HORIZON_INVALID)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


# ── Inputs ──────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class AssetIn:
    id: str
    balance: Decimal
    return_rate: Decimal | None = None  # None = plan default
    is_liquid: bool = True
    withdrawal_priority: int = 100
    order_index: int = 0


@dataclass(frozen=True)
class LiabilityIn:
    id: str
    balance: Decimal
    interest_rate: Decimal = ZERO
    monthly_payment: Decimal | None = None
    remaining_term_months: int | None = None
    extra_monthly_payment: Decimal = ZERO


@dataclass(frozen=True)
class IncomeStreamIn:
    id: str
    amount_monthly: Decimal
    start_age: int | None = None
    end_mode: str = "retirement"  # retirement | age | lifespan
    end_age: int | None = None
    real_growth_rate: Decimal = ZERO


@dataclass(frozen=True)
class ExpenseIn:
    id: str
    amount: Decimal
    kind: str  # one_time | recurring
    start_year: int
    end_year: int | None = None
    frequency: str | None = None  # monthly | quarterly | annual | every_n_years
    interval_years: int | None = None
    real_growth_rate: Decimal = ZERO


@dataclass(frozen=True)
class EngineInput:
    as_of: date
    date_of_birth: date | None
    retirement_age: int
    lifespan_age: int
    inflation_rate: Decimal
    default_return_rate: Decimal
    current_living_expense_monthly: Decimal
    target_monthly_income: Decimal  # resolved effective retirement target, today's money
    assets: tuple[AssetIn, ...] = ()
    liabilities: tuple[LiabilityIn, ...] = ()
    income_streams: tuple[IncomeStreamIn, ...] = ()
    expenses: tuple[ExpenseIn, ...] = ()
    extra_monthly_savings: Decimal = ZERO  # lever: added to the pool until retirement
    extra_monthly_income: Decimal = ZERO  # lever: synthetic income until retirement
    return_shift: Decimal = ZERO  # lever: additive shift on every asset return and the pool


@dataclass(frozen=True)
class EngineOverrides:
    """The pure (schema-free) form of a scenario's override set."""

    retirement_age: int | None = None
    extra_monthly_savings: Decimal = ZERO
    income_increase_monthly: Decimal = ZERO
    income_increase_percent: Decimal | None = None
    living_expense_reduction_percent: Decimal = ZERO
    debt_paydown_lump_sum: tuple[tuple[str, Decimal], ...] = ()
    extra_monthly_debt_payment: tuple[tuple[str, Decimal], ...] = ()
    target_monthly_income: Decimal | None = None
    target_reduction_percent: Decimal | None = None
    return_shift: Decimal = ZERO
    default_return_rate: Decimal | None = None
    item_returns: tuple[tuple[str, Decimal], ...] = ()


# ── Outputs ─────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class YearRow:
    year: int
    age: int
    phase: str  # accumulation | retirement
    income: Decimal
    living_expense: Decimal
    future_expense: Decimal
    liability_payment: Decimal
    net_cash_flow: Decimal
    withdrawal: Decimal
    unmet_need: Decimal
    assets_end: Decimal
    liabilities_end: Decimal
    net_worth_end: Decimal
    deflator: Decimal
    assets_end_real: Decimal
    net_worth_end_real: Decimal
    savings_pool_end: Decimal
    by_item: tuple[tuple[str, Decimal], ...] | None = None


@dataclass(frozen=True)
class NominalReal:
    nominal: Decimal
    real: Decimal


@dataclass(frozen=True)
class Summary:
    meets_target: bool
    depletion_age: int | None
    effective_target_monthly_income_today: Decimal
    required_capital: NominalReal
    projected_at_retirement: NominalReal
    funded_ratio: Decimal | None
    shortfall: NominalReal
    surplus: NominalReal
    ending_balance: NominalReal
    blended_return_rate: Decimal
    net_worth_now: Decimal
    unmet_need_total: NominalReal


@dataclass(frozen=True)
class ProjectionOutput:
    current_age: int
    retirement_age: int
    lifespan_age: int
    inflation_rate: Decimal
    summary: Summary
    years: tuple[YearRow, ...]
    warnings: tuple[dict, ...]


@dataclass(frozen=True)
class FastResult:
    """Aggregates only - what a solver probe needs."""

    feasible: bool
    depletion_age: int | None
    unmet_nominal: Decimal
    unmet_real: Decimal
