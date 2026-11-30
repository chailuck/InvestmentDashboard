"""Yearly projection loop, liability amortisation, derived lump sum (required
capital), funded ratio and depletion age - ADR-028 design section 4.

Pure ``Decimal`` arithmetic (context ``prec=34``, ``ROUND_HALF_EVEN``); no
floats, no clock, no I/O. Internal values are never rounded; every OUTPUT
amount is quantised once to 0.0001 (ROUND_HALF_UP) and rates/ratios to 6 dp.

Conventions (design 4.1 / 4.3):
  * annual steps, year k = 1..N, N = lifespan_age - current_age;
  * every input is in today's money; the flow price index of year k is
    ``(1+inflation)^(k-1)`` and the deflator of an END-of-year balance is
    ``(1+inflation)^k``;
  * a deficit is drawn at the START of the year (pool first, then liquid
    assets by (withdrawal_priority, order_index)); returns accrue on the
    post-draw balance; surpluses (and the extra-savings lever) are deposited
    at year END into the implicit savings pool.
"""

from __future__ import annotations

from decimal import (
    ROUND_HALF_EVEN,
    ROUND_HALF_UP,
    Context,
    Decimal,
    InvalidOperation,
    localcontext,
)

from .age import age_on
from .models import (
    ONE,
    ZERO,
    AssetIn,
    EngineError,
    EngineInput,
    ExpenseIn,
    FastResult,
    LiabilityIn,
    NominalReal,
    ProjectionOutput,
    Summary,
    YearRow,
)

CTX = Context(prec=34, rounding=ROUND_HALF_EVEN)
Q4 = Decimal("0.0001")
Q6 = Decimal("0.000001")
EPS = Decimal("0.005")  # unmet need / residual balance below this is "zero"
LIABILITY_CAP = Decimal("1e15")
MAX_HORIZON_YEARS = 100
TWELVE = Decimal(12)


def q4(value: Decimal) -> Decimal:
    try:
        return value.quantize(Q4, rounding=ROUND_HALF_UP)
    except InvalidOperation:  # > 34 significant digits - not representable, keep as is
        return value


def q6(value: Decimal) -> Decimal:
    try:
        return value.quantize(Q6, rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return value


# ── Validation & small helpers ──────────────────────────────────────────────


def _validate(inp: EngineInput) -> tuple[int, int]:
    """Returns ``(current_age, N)`` or raises :class:`EngineError`."""
    if inp.date_of_birth is None:
        raise EngineError("DOB_REQUIRED", "Date of birth is required to run a projection")
    if inp.date_of_birth > inp.as_of:
        raise EngineError("DOB_IN_FUTURE", "Date of birth is after the as-of date")
    age0 = age_on(inp.date_of_birth, inp.as_of)
    horizon = inp.lifespan_age - age0
    if horizon <= 0:
        raise EngineError("HORIZON_INVALID", "Current age is at or beyond the plan lifespan age")
    if horizon > MAX_HORIZON_YEARS:
        raise EngineError("HORIZON_INVALID", "Projection horizon exceeds 100 years")
    if inp.retirement_age >= inp.lifespan_age:
        raise EngineError("HORIZON_INVALID", "Retirement age must be below the lifespan age")
    return age0, horizon


def _asset_rate(asset: AssetIn, inp: EngineInput) -> Decimal:
    base = asset.return_rate if asset.return_rate is not None else inp.default_return_rate
    return base + inp.return_shift


def _blended(inp: EngineInput) -> Decimal:
    """Balance-weighted return over included LIQUID assets; the (shifted)
    default when there is nothing liquid to weight."""
    total = ZERO
    weighted = ZERO
    for asset in inp.assets:
        if asset.is_liquid:
            total += asset.balance
            weighted += asset.balance * _asset_rate(asset, inp)
    if total <= 0:
        return inp.default_return_rate + inp.return_shift
    return weighted / total


def blended_return(inp: EngineInput) -> Decimal:
    """Public, context-safe blended return (unrounded)."""
    with _local():
        return _blended(inp)


def _local():
    return localcontext(CTX)


def _liability_payment(liability: LiabilityIn) -> Decimal:
    if liability.monthly_payment:
        base = liability.monthly_payment
    elif liability.remaining_term_months:
        n = liability.remaining_term_months
        monthly_rate = liability.interest_rate / TWELVE
        if monthly_rate > 0:
            base = liability.balance * monthly_rate / (ONE - (ONE + monthly_rate) ** (-n))
        else:
            base = liability.balance / Decimal(n)
    else:
        base = ZERO
    return base + liability.extra_monthly_payment


def _occurrence(expense: ExpenseIn, year: int) -> Decimal:
    """Today's-money amount that falls in calendar ``year`` (0 when none)."""
    if year < expense.start_year:
        return ZERO
    if expense.kind == "one_time":
        return expense.amount if year == expense.start_year else ZERO
    if expense.end_year is not None and year > expense.end_year:
        return ZERO
    freq = expense.frequency
    if freq == "monthly":
        return expense.amount * 12
    if freq == "quarterly":
        return expense.amount * 4
    if freq == "annual":
        return expense.amount
    if freq == "every_n_years" and expense.interval_years:
        return expense.amount if (year - expense.start_year) % expense.interval_years == 0 else ZERO
    return ZERO


# ── Core simulation ─────────────────────────────────────────────────────────


def _simulate(inp: EngineInput, *, record: bool, include_items: bool):  # noqa: C901 - one cohesive loop
    age0, horizon = _validate(inp)
    retirement_age = inp.retirement_age
    lifespan = inp.lifespan_age
    one_i = ONE + inp.inflation_rate
    k_ret = 1 if retirement_age <= age0 else retirement_age - age0 + 1

    assets = inp.assets
    bal = [a.balance for a in assets]
    factor = [ONE + _asset_rate(a, inp) for a in assets]
    liquid_order = sorted(
        (i for i, a in enumerate(assets) if a.is_liquid),
        key=lambda i: (assets[i].withdrawal_priority, assets[i].order_index),
    )
    pool = ZERO
    pool_factor = ONE + inp.default_return_rate + inp.return_shift

    liabilities = inp.liabilities
    liab = [x.balance for x in liabilities]
    liab_pay = [_liability_payment(x) for x in liabilities]
    liab_rate = [x.interest_rate / TWELVE for x in liabilities]
    growing: list[bool] = [False] * len(liabilities)

    stream_end = []
    for s in inp.income_streams:
        if s.end_mode == "retirement":
            stream_end.append(retirement_age)
        elif s.end_mode == "lifespan":
            stream_end.append(lifespan)
        else:
            stream_end.append(s.end_age if s.end_age is not None else lifespan)

    net_worth_now = sum(bal, ZERO) - sum(liab, ZERO)
    initial_total_assets = sum(bal, ZERO)

    depletion_age: int | None = None
    cum_unmet = ZERO
    cum_unmet_real = ZERO
    deficits: list[Decimal] = []
    projected_at_ret = ZERO
    rows: list[YearRow] = []

    pi = ONE  # flow price index of year k
    last_assets_end = ZERO
    for k in range(1, horizon + 1):
        age = age0 + k - 1
        year = inp.as_of.year + k - 1
        retired = age >= retirement_age
        deflator = pi * one_i  # (1+i)^k - deflator of the END of year k

        # 1. cash-flow components (nominal)
        income = ZERO
        for idx, s in enumerate(inp.income_streams):
            if s.start_age is not None and age < s.start_age:
                continue
            if age >= stream_end[idx]:
                continue
            amount = s.amount_monthly * TWELVE * pi
            if s.real_growth_rate != 0:
                amount *= (ONE + s.real_growth_rate) ** (k - 1)
            income += amount
        if inp.extra_monthly_income != 0 and age < retirement_age:
            income += inp.extra_monthly_income * TWELVE * pi

        monthly_living = inp.target_monthly_income if retired else inp.current_living_expense_monthly
        living = monthly_living * TWELVE * pi

        future = ZERO
        for e in inp.expenses:
            occurrence = _occurrence(e, year)
            if occurrence != 0:
                amount = occurrence * pi
                if e.real_growth_rate != 0:
                    amount *= (ONE + e.real_growth_rate) ** (k - 1)
                future += amount

        debt_paid = ZERO
        for j in range(len(liab)):
            balance = liab[j]
            if balance <= 0:
                continue
            start = balance
            payment = liab_pay[j]
            rate = liab_rate[j]
            for _ in range(12):
                interest = balance * rate
                due = payment if payment < balance + interest else balance + interest
                balance = balance + interest - due
                debt_paid += due
                if balance <= EPS:
                    balance = ZERO
                    break
                if balance > LIABILITY_CAP:
                    balance = LIABILITY_CAP
            liab[j] = balance
            if balance > start:
                growing[j] = True

        net_cf = income - living - future - debt_paid

        if k == k_ret:
            projected_at_ret = pool + sum((bal[i] for i in liquid_order), ZERO)

        # 2. start-of-year draw for a deficit
        need = -net_cf if net_cf < 0 else ZERO
        drawn = ZERO
        if need > 0:
            take = need if need < pool else pool
            pool -= take
            drawn += take
            for i in liquid_order:
                if drawn >= need:
                    break
                remaining = need - drawn
                take = remaining if remaining < bal[i] else bal[i]
                bal[i] -= take
                drawn += take
        unmet = need - drawn
        if unmet > EPS and depletion_age is None:
            depletion_age = age
        cum_unmet += unmet
        cum_unmet_real += unmet / pi
        if k >= k_ret and record:
            deficits.append(need)

        # 3. growth on post-draw balances (illiquid assets too)
        for i in range(len(bal)):
            bal[i] *= factor[i]
        pool *= pool_factor

        # 4. year-end deposits
        if net_cf > 0:
            pool += net_cf
        if inp.extra_monthly_savings != 0 and not retired:
            pool += inp.extra_monthly_savings * TWELVE * pi

        if record:
            assets_end = pool + sum(bal, ZERO)
            liabilities_end = sum(liab, ZERO)
            net_worth = assets_end - liabilities_end
            last_assets_end = assets_end
            by_item = None
            if include_items:
                by_item = tuple((assets[i].id, q4(bal[i])) for i in range(len(assets)))
            rows.append(
                YearRow(
                    year=year,
                    age=age,
                    phase="retirement" if retired else "accumulation",
                    income=q4(income),
                    living_expense=q4(living),
                    future_expense=q4(future),
                    liability_payment=q4(debt_paid),
                    net_cash_flow=q4(net_cf),
                    withdrawal=q4(drawn),
                    unmet_need=q4(unmet),
                    assets_end=q4(assets_end),
                    liabilities_end=q4(liabilities_end),
                    net_worth_end=q4(net_worth),
                    deflator=q6(deflator),
                    assets_end_real=q4(assets_end / deflator),
                    net_worth_end_real=q4(net_worth / deflator),
                    savings_pool_end=q4(pool),
                    by_item=by_item,
                )
            )
        pi = deflator

    fast = FastResult(
        feasible=depletion_age is None,
        depletion_age=depletion_age,
        unmet_nominal=cum_unmet,
        unmet_real=cum_unmet_real,
    )
    if not record:
        return fast, None

    # ── Derived lump sum (design 4.4) ───────────────────────────────────────
    blended = _blended(inp)
    discount = ONE + blended
    required = ZERO
    for deficit in reversed(deficits):
        required = deficit + required / discount
    real_div = one_i ** (k_ret - 1)
    required_real = required / real_div
    projected_real = projected_at_ret / real_div
    shortfall = required - projected_at_ret if required > projected_at_ret else ZERO
    surplus = projected_at_ret - required if projected_at_ret > required else ZERO
    funded = (projected_at_ret / required) if required > 0 else None
    end_div = one_i**horizon

    warnings: list[dict] = []
    if retirement_age < age0:
        warnings.append({"code": "ALREADY_RETIRED"})
    if initial_total_assets == 0:
        warnings.append({"code": "NO_ASSETS"})
    for j, flag in enumerate(growing):
        if flag:
            warnings.append({"code": "LIABILITY_GROWING", "planItemId": liabilities[j].id})

    summary = Summary(
        meets_target=depletion_age is None,
        depletion_age=depletion_age,
        effective_target_monthly_income_today=q4(inp.target_monthly_income),
        required_capital=NominalReal(q4(required), q4(required_real)),
        projected_at_retirement=NominalReal(q4(projected_at_ret), q4(projected_real)),
        funded_ratio=q6(funded) if funded is not None else None,
        shortfall=NominalReal(q4(shortfall), q4(shortfall / real_div)),
        surplus=NominalReal(q4(surplus), q4(surplus / real_div)),
        ending_balance=NominalReal(q4(last_assets_end), q4(last_assets_end / end_div)),
        blended_return_rate=q6(blended),
        net_worth_now=q4(net_worth_now),
        unmet_need_total=NominalReal(q4(cum_unmet), q4(cum_unmet_real)),
    )
    output = ProjectionOutput(
        current_age=age0,
        retirement_age=retirement_age,
        lifespan_age=lifespan,
        inflation_rate=inp.inflation_rate,
        summary=summary,
        years=tuple(rows),
        warnings=tuple(warnings),
    )
    return fast, output


def run_projection(inp: EngineInput, *, include_items: bool = False) -> ProjectionOutput:
    """Full projection with per-year rows and the summary."""
    with _local():
        _, output = _simulate(inp, record=True, include_items=include_items)
    assert output is not None
    return output


def run_fast(inp: EngineInput) -> FastResult:
    """Aggregates + depletion age only (solver probes; no per-year rows)."""
    with _local():
        fast, _ = _simulate(inp, record=False, include_items=False)
    return fast
