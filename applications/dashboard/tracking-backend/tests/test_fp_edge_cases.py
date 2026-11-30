"""Edge / failure-path tests for the financial-plan services and engine that
the happy-path API suites do not reach (race handling, defensive branches,
resource limits)."""

from __future__ import annotations

import uuid
from decimal import Decimal as D
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.engine import ExpenseIn, FastResult, SolveOutcome
from app.engine import projection as proj
from app.engine import solvers
from app.engine.projection import CTX, q4, q6
from app.models.fp_plan_item import FpPlanItem
from app.models.item_type import SYSTEM_ITEM_TYPE_IDS
from app.services.financial_plan import common, plan_service, solver_service
from app.services.financial_plan.errors import FpError

from .conftest import make_token
from .engine.factories import make_input
from .fp_helpers import FP, TR, add_item, asset_body, make_plan, set_dob, tracked_set


# ── engine ─────────────────────────────────────────────────────────────────


def test_quantisers_survive_values_wider_than_the_context():
    from decimal import localcontext

    with localcontext(CTX):
        huge = D("1e40")
        assert q4(huge) == huge and q6(huge) == huge  # no InvalidOperation
        assert q4(D("1.23456")) == D("1.2346") and q6(D("1.2345675")) == D("1.234568")


def test_horizon_longer_than_100_years_is_rejected():
    from app.engine import EngineError, run_projection

    with pytest.raises(EngineError) as exc:
        run_projection(make_input(age=18, retirement_age=60, lifespan_age=120))
    assert exc.value.code == "HORIZON_INVALID" and "100" in exc.value.message


def test_malformed_recurring_expense_contributes_nothing():
    for freq, interval in ((None, None), ("every_n_years", None), ("fortnightly", None)):
        expense = ExpenseIn("e", D("1"), "recurring", 2026, 2030, freq, interval)
        assert proj._occurrence(expense, 2027) == 0


def _fake_run_fast(feasible_fn):
    def run(inp):
        ok = feasible_fn(inp)
        return FastResult(feasible=ok, depletion_age=None if ok else 60, unmet_nominal=D(0), unmet_real=D(0))

    return run


def test_additive_solver_reports_not_converged_when_the_rounded_answer_is_infeasible(monkeypatch):
    # non-monotone probe: feasible from 1000.5 upwards except exactly 1001 (the rounded-up answer)
    monkeypatch.setattr(
        solvers,
        "run_fast",
        _fake_run_fast(lambda i: i.extra_monthly_savings >= D("1000.5") and i.extra_monthly_savings != 1001),
    )
    out = solvers.solve_extra_monthly_savings(make_input(target="1"))
    assert out.status == "unreachable" and out.reason == "not_converged" and out.confirm_input is None


def test_max_income_solver_reports_not_converged_when_the_rounded_answer_is_infeasible(monkeypatch):
    monkeypatch.setattr(
        solvers,
        "run_fast",
        _fake_run_fast(lambda i: i.target_monthly_income <= D("500.5") and i.target_monthly_income != 500),
    )
    out = solvers.solve_max_sustainable_income(make_input(target="100"))
    assert out.status == "unreachable" and out.reason == "not_converged"


# ── service helpers ────────────────────────────────────────────────────────


async def test_commit_and_flush_races_become_409_after_rollback():
    db = AsyncMock()
    db.commit.side_effect = IntegrityError("stmt", {}, type("O", (Exception,), {"sqlstate": "23505"})("dup"))
    with pytest.raises(FpError) as exc:
        await common.commit_or_conflict(db, "Duplicate thing")
    assert exc.value.status_code == 409 and exc.value.detail == "Duplicate thing"
    db.rollback.assert_awaited_once()

    db = AsyncMock()
    db.flush.side_effect = IntegrityError("stmt", {}, type("O", (Exception,), {"sqlstate": "23505"})("dup"))
    with pytest.raises(FpError) as exc:
        await common.flush_or_conflict(db, "Duplicate other")
    assert exc.value.status_code == 409
    db.rollback.assert_awaited_once()


async def test_copy_name_exhaustion_is_a_409(monkeypatch):
    monkeypatch.setattr(plan_service, "_name_taken", AsyncMock(return_value=True))
    with pytest.raises(FpError) as exc:
        await plan_service._copy_name(AsyncMock(), uuid.uuid4(), "Plan")
    assert exc.value.status_code == 409


def test_dispatch_routes_every_lever_and_rejects_unknown(monkeypatch):
    base = make_input(age=40, retirement_age=60, lifespan_age=85, target="70000", asset="2000000")
    for lever in ("retirement_age", "extra_monthly_savings", "income_increase", "max_sustainable_income", "required_return"):
        out = solver_service._dispatch(lever, base, lambda: False)
        assert isinstance(out, SolveOutcome) and out.lever == lever
    with pytest.raises(HTTPException) as exc:
        solver_service._dispatch("luck", base, lambda: False)
    assert exc.value.status_code == 400


def test_overrides_with_solution_covers_every_lever():
    cases = {
        "retirement_age": ("retirementAge", None),
        "extra_monthly_savings": ("cashFlow", "extraMonthlySavings"),
        "income_increase": ("cashFlow", "incomeIncreaseMonthly"),
        "max_sustainable_income": ("retirementIncome", "targetMonthlyIncome"),
        "required_return": ("investmentReturn", "returnShift"),
    }
    for lever, (section, key) in cases.items():
        outcome = SolveOutcome(lever=lever, status="solved", unit="x", override_value=D("0.05") if lever == "required_return" else D("58"))
        stored = solver_service._overrides_with_solution(None, lever, outcome).to_storage()
        assert (stored[section] if key is None else stored[section][key]) is not None


# ── HTTP-level defensive paths ─────────────────────────────────────────────


async def test_token_with_non_uuid_subject_is_401(engine):
    from httpx import ASGITransport, AsyncClient

    from app.database.session import get_db
    from main import fastapi_app

    from .conftest import _make_db_override

    token, _ = make_token("not-a-uuid")
    fastapi_app.dependency_overrides[get_db] = _make_db_override(engine)
    try:
        async with AsyncClient(
            transport=ASGITransport(app=fastapi_app), base_url="http://test", headers={"Authorization": f"Bearer {token}"}
        ) as c:
            resp = await c.get(f"{FP}/plans")
    finally:
        fastapi_app.dependency_overrides.clear()
    assert resp.status_code == 401 and "subject" in resp.json()["detail"]


async def test_projection_refuses_plans_with_more_items_than_the_cap(auth_client, monkeypatch):
    await set_dob(auth_client, 50)
    plan = await make_plan(auth_client)
    await add_item(auth_client, plan["id"])
    await add_item(auth_client, plan["id"])
    monkeypatch.setattr(get_settings(), "fp_max_items_per_plan", 1)
    resp = await auth_client.post(f"{FP}/plans/{plan['id']}/projection", json={})
    assert resp.status_code == 422 and resp.json()["detail"]["code"] == "TOO_MANY_ITEMS"


async def test_freeze_without_any_value_is_409(auth_client, db_session):
    set_id, _ = await tracked_set(auth_client, [("A", "Bank account", 10, False)])
    plan = await make_plan(auth_client)
    item = (
        await auth_client.post(f"{FP}/plans/{plan['id']}/items/import-tracking-set", json={"trackingSetId": set_id})
    ).json()["items"][0]
    for lst in (await auth_client.get(f"{TR}/sets/{set_id}/update-lists")).json():
        await auth_client.delete(f"{TR}/update-lists/{lst['id']}")
    await db_session.execute(
        update(FpPlanItem).where(FpPlanItem.id == uuid.UUID(item["id"])).values(live_cache_amount=None, live_cache_as_of=None)
    )
    await db_session.commit()
    resp = await auth_client.post(f"{FP}/plans/{plan['id']}/items/{item['id']}/freeze")
    assert resp.status_code == 409 and "No live or cached value" in resp.json()["detail"]


async def test_refresh_follows_a_changed_tracking_item_type(auth_client):
    set_id, ids = await tracked_set(auth_client, [("A", "Bank account", 10, False)])
    plan = await make_plan(auth_client)
    item = (
        await auth_client.post(f"{FP}/plans/{plan['id']}/items/import-tracking-set", json={"trackingSetId": set_id})
    ).json()["items"][0]
    assert item["itemType"]["label"] == "Bank account"

    changed = await auth_client.put(
        f"{TR}/items/{ids['A']}", json={"typeId": SYSTEM_ITEM_TYPE_IDS["Investment Account"]}
    )
    assert changed.status_code == 200, changed.text
    assert (await auth_client.post(f"{FP}/plans/{plan['id']}/items/refresh")).json() == {"updated": 1}
    after = (await auth_client.get(f"{FP}/plans/{plan['id']}/items")).json()[0]
    assert after["itemType"]["label"] == "Investment Account"


async def test_asset_body_roundtrips_unicode_names(auth_client):
    plan = await make_plan(auth_client, name="แผนเกษียณ 🎯")
    item = await add_item(auth_client, plan["id"], **asset_body(name="กองทุน SET"))
    assert plan["name"] == "แผนเกษียณ 🎯" and item["name"] == "กองทุน SET"


async def test_logs_never_contain_amounts_dob_names_or_override_bodies(auth_client, caplog):
    import logging

    from .fp_helpers import add_scenario, add_stream, add_template

    caplog.set_level(logging.DEBUG)
    assert (await auth_client.put(f"{FP}/profile", json={"dateOfBirth": "1966-03-17"})).status_code == 200
    plan = await make_plan(auth_client, name="SecretPlanName", currentLivingExpenseMonthly=7654321)
    await add_item(auth_client, plan["id"], name="SecretFundName", amount=1234567.89)
    await add_stream(auth_client, plan["id"], name="SecretSalary", amountMonthly=8765432)
    tpl = await add_template(auth_client, name="SecretTemplate", amount=5555555)
    await auth_client.post(f"{FP}/plans/{plan['id']}/expenses/from-template", json={"templateId": tpl["id"]})
    scn = await add_scenario(auth_client, plan["id"], {"cashFlow": {"extraMonthlySavings": 9191919}}, name="SecretScenario")
    body = {"asOfDate": "2026-01-01"}
    assert (await auth_client.post(f"{FP}/plans/{plan['id']}/projection", json={**body, "scenarioId": scn["id"]})).status_code == 200
    assert (await auth_client.post(f"{FP}/plans/{plan['id']}/compare", json={**body, "scenarioIds": [scn["id"]]})).status_code == 200
    solved = await auth_client.post(
        f"{FP}/plans/{plan['id']}/solve",
        json={"lever": "extra_monthly_savings", "params": body, "saveAsScenario": {"name": "SecretSaved"}},
    )
    assert solved.status_code == 200

    logged = caplog.text
    assert "fp " in logged  # the module does log (ids / counts only)
    for secret in (
        "1966", "03-17", "1234567", "7654321", "8765432", "5555555", "9191919",
        "SecretPlanName", "SecretFundName", "SecretSalary", "SecretTemplate", "SecretScenario", "SecretSaved",
    ):
        assert secret not in logged, secret
