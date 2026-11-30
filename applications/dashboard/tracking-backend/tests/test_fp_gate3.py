"""Gate 3 remediation tests: solver queueing / transaction handling (M1),
atomic rate limiter (M2), sqlstate-aware integrity mapping (m1) and
save-as-scenario preconditions (m2)."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.services.financial_plan import common, rate_limit, solver_service
from app.services.financial_plan.errors import FpError

from .fp_helpers import FP, add_scenario
from .test_fp_projection_api import AS_OF, _needy_plan


def _solve_body(lever="retirement_age", **extra):
    return {"lever": lever, "params": {"asOfDate": AS_OF}, **extra}


# ── M1 ─────────────────────────────────────────────────────────────────────


async def test_saturated_solver_returns_bounded_503(auth_client, monkeypatch):
    plan = await _needy_plan(auth_client)
    monkeypatch.setattr(get_settings(), "fp_solver_concurrency", 1)
    monkeypatch.setattr(get_settings(), "fp_solver_queue_timeout_seconds", 0.2)
    solver_service._semaphores.clear()
    sem = solver_service._semaphore()
    await sem.acquire()  # occupy the only slot
    try:
        resp = await auth_client.post(f"{FP}/plans/{plan['id']}/solve", json=_solve_body())
    finally:
        sem.release()
        solver_service._semaphores.clear()
    assert resp.status_code == 503
    assert "busy" in resp.json()["detail"] and resp.headers["retry-after"] == "5"


async def test_queue_time_does_not_consume_the_solve_budget(auth_client, monkeypatch):
    plan = await _needy_plan(auth_client)
    monkeypatch.setattr(get_settings(), "fp_solver_concurrency", 1)
    monkeypatch.setattr(get_settings(), "fp_solver_queue_timeout_seconds", 5.0)
    monkeypatch.setattr(get_settings(), "fp_solver_timeout_seconds", 0.3)  # shorter than the wait below
    solver_service._semaphores.clear()
    sem = solver_service._semaphore()
    await sem.acquire()

    async def release_later():
        await asyncio.sleep(0.6)
        sem.release()

    task = asyncio.create_task(release_later())
    resp = await auth_client.post(f"{FP}/plans/{plan['id']}/solve", json=_solve_body("extra_monthly_savings"))
    await task
    solver_service._semaphores.clear()
    body = resp.json()
    assert resp.status_code == 200
    assert body["status"] == "solved" and body["evaluations"] > 0  # not a bogus 0-evaluation timeout


async def test_slot_is_released_after_a_failed_solve(auth_client, monkeypatch):
    plan = await _needy_plan(auth_client)
    monkeypatch.setattr(get_settings(), "fp_solver_concurrency", 1)
    solver_service._semaphores.clear()
    bad = await auth_client.post(
        f"{FP}/plans/{plan['id']}/solve", json={"lever": "retirement_age", "params": {"asOfDate": "1800-01-01"}}
    )
    assert bad.status_code == 422
    ok = await auth_client.post(f"{FP}/plans/{plan['id']}/solve", json=_solve_body())
    assert ok.status_code == 200  # the single slot was not leaked
    solver_service._semaphores.clear()


async def test_read_transaction_ends_before_waiting_for_a_slot(auth_client, monkeypatch):
    plan = await _needy_plan(auth_client)
    order: list[str] = []
    real_commit = AsyncSession.commit
    sem_cls = type(solver_service._semaphore())
    real_acquire = sem_cls.acquire

    async def spy_commit(self):
        order.append("commit")
        return await real_commit(self)

    async def spy_acquire(self):
        order.append("acquire")
        return await real_acquire(self)

    monkeypatch.setattr(AsyncSession, "commit", spy_commit)
    monkeypatch.setattr(sem_cls, "acquire", spy_acquire)
    resp = await auth_client.post(f"{FP}/plans/{plan['id']}/solve", json=_solve_body())
    assert resp.status_code == 200
    assert order.index("commit") < order.index("acquire")


# ── M2 ─────────────────────────────────────────────────────────────────────


async def test_rate_limit_uses_one_atomic_self_healing_eval(fake_redis):
    fake_redis.eval.return_value = 1
    await rate_limit.enforce_rate_limit("u1", "solve", 5)
    fake_redis.eval.assert_awaited_once()
    script, numkeys, key, window = fake_redis.eval.await_args.args
    assert (numkeys, key, window) == (1, "fp:rl:solve:u1", 60)
    assert "INCR" in script and "EXPIRE" in script
    assert "TTL" in script and "< 0" in script  # a key without expiry is re-armed (no permanent 429)


async def test_rate_limit_boundaries_and_redis_failure(fake_redis):
    fake_redis.eval.return_value = 5
    await rate_limit.enforce_rate_limit("u", "solve", 5)  # at the limit: allowed
    fake_redis.eval.return_value = 6
    with pytest.raises(FpError) as over:
        await rate_limit.enforce_rate_limit("u", "solve", 5)
    assert over.value.status_code == 429

    from redis.exceptions import RedisError

    fake_redis.eval.side_effect = RedisError("down")
    with pytest.raises(FpError) as down:
        await rate_limit.enforce_rate_limit("u", "solve", 5)
    assert down.value.status_code == 503


# ── m1 ─────────────────────────────────────────────────────────────────────


class _Orig(Exception):
    def __init__(self, sqlstate):
        self.sqlstate = sqlstate


@pytest.mark.parametrize(
    ("sqlstate", "status", "text"),
    [
        ("23505", 409, "Duplicate thing"),  # unique violation keeps the caller's message
        ("23503", 409, "no longer exists"),  # FK violation
        ("23514", 422, "database constraint"),  # CHECK violation is NOT labelled a duplicate
        (None, 422, "database constraint"),
    ],
)
@pytest.mark.parametrize("op", ["commit", "flush"])
async def test_integrity_errors_are_mapped_by_sqlstate(op, sqlstate, status, text):
    db = AsyncMock()
    getattr(db, op).side_effect = IntegrityError("stmt", {}, _Orig(sqlstate))
    fn = common.commit_or_conflict if op == "commit" else common.flush_or_conflict
    with pytest.raises(FpError) as exc:
        await fn(db, "Duplicate thing")
    assert exc.value.status_code == status and text in exc.value.detail
    if sqlstate != "23505":
        assert "Duplicate thing" not in exc.value.detail
    db.rollback.assert_awaited_once()


# ── m2 ─────────────────────────────────────────────────────────────────────


async def test_save_preconditions_are_validated_before_any_solving(auth_client, monkeypatch):
    plan = await _needy_plan(auth_client)
    pct = await add_scenario(auth_client, plan["id"], {"cashFlow": {"incomeIncreasePercent": 0.1}}, name="Pct")
    calls = {"n": 0}
    real = solver_service._dispatch

    def counting(*args, **kwargs):
        calls["n"] += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(solver_service, "_dispatch", counting)

    exclusive = _solve_body("income_increase", baseScenarioId=pct["id"], saveAsScenario={"name": "X"})
    assert (await auth_client.post(f"{FP}/plans/{plan['id']}/solve", json=exclusive)).status_code == 400
    assert calls["n"] == 0

    monkeypatch.setattr(get_settings(), "fp_max_scenarios_per_plan", 1)  # the plan already holds one
    capped = _solve_body(saveAsScenario={"name": "Another"})
    assert (await auth_client.post(f"{FP}/plans/{plan['id']}/solve", json=capped)).status_code == 409
    taken = _solve_body(saveAsScenario={"name": "Pct"})
    assert (await auth_client.post(f"{FP}/plans/{plan['id']}/solve", json=taken)).status_code == 409
    assert calls["n"] == 0  # none of the rejected requests ran the solver


async def test_unsavable_solution_keeps_the_result_with_a_warning(auth_client, monkeypatch):
    plan = await _needy_plan(auth_client)

    def refuse(*args, **kwargs):
        raise FpError(400, "out of range")

    monkeypatch.setattr(solver_service, "_overrides_with_solution", refuse)
    resp = await auth_client.post(
        f"{FP}/plans/{plan['id']}/solve", json=_solve_body(saveAsScenario={"name": "Nope"})
    )
    body = resp.json()
    assert resp.status_code == 200 and body["status"] == "solved"  # the solve work is not thrown away
    assert body["savedScenarioId"] is None and {"code": "SCENARIO_NOT_SAVED"} in body["warnings"]
    assert (await auth_client.get(f"{FP}/plans/{plan['id']}/scenarios")).json() == []
