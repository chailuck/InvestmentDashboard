"""The five lever solvers (ADR-028 design section 5) - pure ``Decimal``.

Every solver searches over ``feasible(params) = run_fast(input with params)
.depletion_age is None`` and returns the FEASIBLE-side value. They never
mutate the plan: a solver receives the (already scenario-adjusted) base
``EngineInput`` and builds probe inputs with ``dataclasses.replace``.

Lever          variable               bounds                      method / tolerance / max iterations
retirement_age integer R              [max(age,18), lifespan-1]   integer bisection, tol 0, <= 8 probes, verify+linear fallback
extra savings  S THB/mo >= 0          [0, 50k..10M]               real bisection, tol 1, 60 iterations, rounded UP to whole THB
income increase I THB/mo >= 0         same as savings             same
max income     M THB/mo (target)      [0, 100k..50M]              real bisection, tol 1, 60 iterations, rounded DOWN to whole THB
required return d additive shift      [-0.10, +0.25]              real bisection, tol 0.00001, 60 iterations

``should_stop`` (optional) is polled before every evaluation; when it returns
True the solver stops and reports ``status="unreachable", reason="timeout"``
with the best feasible value found so far (design 5.5).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from .age import age_on
from .models import ZERO, EngineInput, FastResult
from .projection import blended_return, run_fast

LEVER_RETIREMENT_AGE = "retirement_age"
LEVER_EXTRA_SAVINGS = "extra_monthly_savings"
LEVER_INCOME_INCREASE = "income_increase"
LEVER_MAX_INCOME = "max_sustainable_income"
LEVER_REQUIRED_RETURN = "required_return"
LEVERS = (
    LEVER_RETIREMENT_AGE,
    LEVER_EXTRA_SAVINGS,
    LEVER_INCOME_INCREASE,
    LEVER_MAX_INCOME,
    LEVER_REQUIRED_RETURN,
)

MAX_BISECTION_ITERATIONS = 60
SAVINGS_FLOOR_START = Decimal(50_000)
SAVINGS_CAP = Decimal(10_000_000)
MAX_INCOME_FLOOR_START = Decimal(100_000)
MAX_INCOME_CAP = Decimal(50_000_000)
MAX_DOUBLINGS = 6
THB_TOLERANCE = Decimal(1)
RETURN_LO = Decimal("-0.10")
RETURN_HI = Decimal("0.25")
RETURN_TOLERANCE = Decimal("0.00001")
RETURN_IMPLAUSIBLE_ABOVE = Decimal("0.12")
WHOLE = Decimal(1)


@dataclass
class SolveOutcome:
    lever: str
    status: str  # solved | already_met | unreachable
    unit: str
    value: Decimal | None = None
    baseline_value: Decimal | None = None
    iterations: int = 0
    evaluations: int = 0
    tolerance: Decimal = ZERO
    reason: str | None = None
    closest_value: Decimal | None = None
    closest_unmet_real: Decimal | None = None
    target_reduction: Decimal | None = None
    override_value: Decimal | None = None  # the lever variable itself (R, S, I, M or d)
    confirm_input: EngineInput | None = None
    warnings: list[dict] = field(default_factory=list)


class _BudgetExceeded(Exception):
    pass


class _Evaluator:
    def __init__(self, should_stop: Callable[[], bool] | None) -> None:
        self.count = 0
        self._should_stop = should_stop

    def run(self, inp: EngineInput) -> FastResult:
        if self._should_stop is not None and self._should_stop():
            raise _BudgetExceeded
        self.count += 1
        return run_fast(inp)

    def feasible(self, inp: EngineInput) -> bool:
        return self.run(inp).feasible


# ── generic search helpers ─────────────────────────────────────────────────


def bisect_real(
    predicate: Callable[[Decimal], bool], lo: Decimal, hi: Decimal, tol: Decimal, max_iter: int
) -> tuple[Decimal, Decimal, int]:
    """``predicate`` is False at ``lo`` and True at ``hi`` (monotone). Returns
    ``(lo, hi, iterations)`` with ``hi - lo <= tol`` or ``max_iter`` reached."""
    it = 0
    while hi - lo > tol and it < max_iter:
        mid = (lo + hi) / 2
        it += 1
        if predicate(mid):
            hi = mid
        else:
            lo = mid
    return lo, hi, it


def integer_search(
    feasible: Callable[[int], bool], lo: int, hi: int
) -> tuple[int | None, str, int]:
    """Smallest ``R`` in ``[lo, hi]`` with ``feasible(R)``.

    Returns ``(value, status, probes)``; ``status`` is ``already_met`` (R=lo
    feasible), ``unreachable`` (value None; hi infeasible) or ``solved``.
    Integer bisection (exact), verified at the answer and its neighbours; if
    verification contradicts the monotonicity assumption the search falls back
    to a linear scan of ``lo..hi`` (<= 100 evaluations)."""
    probes = 0

    def probe(r: int) -> bool:
        nonlocal probes
        probes += 1
        return feasible(r)

    if probe(lo):
        return lo, "already_met", probes
    if not probe(hi):
        return None, "unreachable", probes

    left, right = lo, hi  # infeasible(left), feasible(right)
    while right - left > 1:
        mid = (left + right) // 2
        if probe(mid):
            right = mid
        else:
            left = mid

    # verify the transition and spot-check monotonicity just above it
    ok = probe(right) and (right == lo or not probe(right - 1))
    if ok and right < hi:
        ok = probe(right + 1)
    if ok:
        return right, "solved", probes

    for r in range(lo, hi + 1):  # linear fallback
        if probe(r):
            return (r, "already_met" if r == lo else "solved", probes)
    return None, "unreachable", probes


def _ceil_whole(value: Decimal) -> Decimal:
    return value.to_integral_value(rounding=ROUND_CEILING)


def _floor_whole(value: Decimal) -> Decimal:
    return value.to_integral_value(rounding=ROUND_FLOOR)


def _closest(ev: _Evaluator, inp: EngineInput) -> Decimal:
    return ev.run(inp).unmet_real


# ── solvers ─────────────────────────────────────────────────────────────────


def solve_retirement_age(
    base: EngineInput, *, should_stop: Callable[[], bool] | None = None
) -> SolveOutcome:
    ev = _Evaluator(should_stop)
    # Precondition check (raises EngineError for DOB_REQUIRED / HORIZON_INVALID ...)
    # before any search; also yields the current age used for the lower bound.
    run_fast(base)
    assert base.date_of_birth is not None
    current_age = age_on(base.date_of_birth, base.as_of)
    out = SolveOutcome(
        lever=LEVER_RETIREMENT_AGE,
        status="unreachable",
        unit="age",
        baseline_value=Decimal(base.retirement_age),
        tolerance=ZERO,
    )
    lo = min(max(current_age, 18), base.lifespan_age - 1)
    hi = base.lifespan_age - 1

    def with_age(r: int) -> EngineInput:
        return replace(base, retirement_age=r)

    best: int | None = None

    def feasible(r: int) -> bool:
        nonlocal best
        ok = ev.feasible(with_age(r))
        if ok and (best is None or r < best):
            best = r
        return ok

    try:
        value, status, probes = integer_search(feasible, lo, hi)
        out.iterations = probes
        if value is None:
            out.status = "unreachable"
            out.reason = "cap_reached"
            out.closest_value = Decimal(hi)
            out.closest_unmet_real = _closest(ev, with_age(hi))
        else:
            out.status = status
            out.value = Decimal(value)
            out.override_value = Decimal(value)
            out.confirm_input = with_age(value)
    except _BudgetExceeded:
        out.status, out.reason = "unreachable", "timeout"
        if best is not None:
            out.value = Decimal(best)
            out.override_value = Decimal(best)
    out.evaluations = ev.count
    return out


def _solve_additive(
    base: EngineInput,
    *,
    lever: str,
    field_name: str,
    should_stop: Callable[[], bool] | None,
) -> SolveOutcome:
    """Shared by extra savings and income increase (identical maths)."""
    ev = _Evaluator(should_stop)
    baseline = getattr(base, field_name)
    out = SolveOutcome(
        lever=lever,
        status="unreachable",
        unit="thb_per_month",
        baseline_value=baseline,
        tolerance=THB_TOLERANCE,
    )

    def with_value(x: Decimal) -> EngineInput:
        return replace(base, **{field_name: x})

    best: Decimal | None = None
    try:
        if ev.feasible(with_value(ZERO)):
            out.status = "already_met"
            out.value = out.override_value = ZERO
            out.confirm_input = with_value(ZERO)
            out.evaluations = ev.count
            return out

        hi = max(SAVINGS_FLOOR_START, base.target_monthly_income * 2)
        hi = min(hi, SAVINGS_CAP)
        lo = ZERO
        found = ev.feasible(with_value(hi))
        doublings = 0
        while not found and doublings < MAX_DOUBLINGS and hi < SAVINGS_CAP:
            lo = hi
            hi = min(hi * 2, SAVINGS_CAP)
            doublings += 1
            found = ev.feasible(with_value(hi))
        if not found:
            out.reason = "cap_reached"
            out.closest_value = hi
            out.closest_unmet_real = _closest(ev, with_value(hi))
            out.evaluations = ev.count
            return out
        best = hi

        lo, hi, iterations = bisect_real(
            lambda x: ev.feasible(with_value(x)), lo, hi, THB_TOLERANCE, MAX_BISECTION_ITERATIONS
        )
        out.iterations = iterations
        value = _ceil_whole(hi)
        if not ev.feasible(with_value(value)):
            out.reason = "not_converged"
            out.evaluations = ev.count
            return out
        out.status = "solved"
        out.value = out.override_value = value
        out.confirm_input = with_value(value)
    except _BudgetExceeded:
        out.status, out.reason = "unreachable", "timeout"
        if best is not None:
            out.value = out.override_value = _ceil_whole(best)
    out.evaluations = ev.count
    return out


def solve_extra_monthly_savings(
    base: EngineInput, *, should_stop: Callable[[], bool] | None = None
) -> SolveOutcome:
    return _solve_additive(
        base, lever=LEVER_EXTRA_SAVINGS, field_name="extra_monthly_savings", should_stop=should_stop
    )


def solve_income_increase(
    base: EngineInput, *, should_stop: Callable[[], bool] | None = None
) -> SolveOutcome:
    return _solve_additive(
        base, lever=LEVER_INCOME_INCREASE, field_name="extra_monthly_income", should_stop=should_stop
    )


def solve_max_sustainable_income(
    base: EngineInput, *, should_stop: Callable[[], bool] | None = None
) -> SolveOutcome:
    ev = _Evaluator(should_stop)
    target = base.target_monthly_income
    out = SolveOutcome(
        lever=LEVER_MAX_INCOME,
        status="unreachable",
        unit="thb_per_month",
        baseline_value=target,
        tolerance=THB_TOLERANCE,
    )

    def with_target(m: Decimal) -> EngineInput:
        return replace(base, target_monthly_income=m)

    best: Decimal | None = None
    try:
        if not ev.feasible(with_target(ZERO)):
            out.reason = "obligations_exceed_assets"
            out.closest_value = ZERO
            out.closest_unmet_real = _closest(ev, with_target(ZERO))
            out.evaluations = ev.count
            return out
        best = ZERO

        lo = ZERO
        hi = min(max(target * 3, MAX_INCOME_FLOOR_START), MAX_INCOME_CAP)
        doublings = 0
        while ev.feasible(with_target(hi)):
            lo = best = hi
            if hi >= MAX_INCOME_CAP or doublings >= MAX_DOUBLINGS:
                # feasible all the way to the search cap: report the cap
                out.status = "solved"
                out.reason = "cap_reached"
                out.value = out.override_value = _floor_whole(hi)
                out.target_reduction = target - out.value
                out.confirm_input = with_target(out.value)
                out.evaluations = ev.count
                return out
            hi = min(hi * 2, MAX_INCOME_CAP)
            doublings += 1

        # feasible(lo), infeasible(hi): bisect on "infeasible"
        lo, hi, iterations = bisect_real(
            lambda m: not ev.feasible(with_target(m)), lo, hi, THB_TOLERANCE, MAX_BISECTION_ITERATIONS
        )
        out.iterations = iterations
        value = _floor_whole(lo)
        if not ev.feasible(with_target(value)):
            out.reason = "not_converged"
            out.evaluations = ev.count
            return out
        out.status = "solved"
        out.value = out.override_value = value
        out.target_reduction = target - value
        out.confirm_input = with_target(value)
    except _BudgetExceeded:
        out.status, out.reason = "unreachable", "timeout"
        if best is not None:
            out.value = out.override_value = _floor_whole(best)
            out.target_reduction = target - out.value
    out.evaluations = ev.count
    return out


def solve_required_return(
    base: EngineInput, *, should_stop: Callable[[], bool] | None = None
) -> SolveOutcome:
    ev = _Evaluator(should_stop)
    out = SolveOutcome(
        lever=LEVER_REQUIRED_RETURN,
        status="unreachable",
        unit="rate",
        baseline_value=blended_return(base),
        tolerance=RETURN_TOLERANCE,
    )

    def with_shift(d: Decimal) -> EngineInput:
        return replace(base, return_shift=base.return_shift + d)

    def finish(d: Decimal) -> None:
        confirm = with_shift(d)
        out.override_value = d
        out.value = blended_return(confirm)
        out.confirm_input = confirm
        if out.value > RETURN_IMPLAUSIBLE_ABOVE:
            out.warnings.append({"code": "RETURN_IMPLAUSIBLE"})

    best: Decimal | None = None
    try:
        if not ev.feasible(with_shift(RETURN_HI)):
            out.reason = "cap_reached"
            out.closest_value = blended_return(with_shift(RETURN_HI))
            out.closest_unmet_real = _closest(ev, with_shift(RETURN_HI))
            out.evaluations = ev.count
            return out
        best = RETURN_HI
        if ev.feasible(with_shift(RETURN_LO)):
            out.status = "already_met"
            finish(RETURN_LO)
            out.evaluations = ev.count
            return out
        lo, hi, iterations = bisect_real(
            lambda d: ev.feasible(with_shift(d)), RETURN_LO, RETURN_HI, RETURN_TOLERANCE, MAX_BISECTION_ITERATIONS
        )
        out.iterations = iterations
        out.status = "solved"
        finish(hi)
    except _BudgetExceeded:
        out.status, out.reason = "unreachable", "timeout"
        if best is not None:
            finish(best)
    out.evaluations = ev.count
    return out
