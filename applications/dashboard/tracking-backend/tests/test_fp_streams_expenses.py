"""Income streams and plan-owned expense snapshots (template copy / resync /
copy-from-plan)."""

from __future__ import annotations

import uuid

import pytest

from app.core.config import get_settings

from .fp_helpers import FP, add_stream, add_template, expense_body, make_plan, stream_body


# ── income streams ─────────────────────────────────────────────────────────


async def test_stream_crud(auth_client):
    plan = await make_plan(auth_client)
    s = await add_stream(auth_client, plan["id"], name="Salary", amountMonthly=80000)
    assert s["amountMonthly"] == 80000.0 and s["endMode"] == "retirement" and s["startAge"] is None
    second = await add_stream(auth_client, plan["id"], name="Pension", startAge=60, endMode="lifespan", amountMonthly=15000)
    assert second["orderIndex"] == 1

    listed = (await auth_client.get(f"{FP}/plans/{plan['id']}/income-streams")).json()
    assert [x["name"] for x in listed] == ["Salary", "Pension"]

    upd = await auth_client.put(
        f"{FP}/plans/{plan['id']}/income-streams/{s['id']}",
        json=stream_body(name="Salary+", amountMonthly=90000, startAge=40, endMode="age", endAge=55, realGrowthRate=0.01),
    )
    assert upd.status_code == 200
    assert upd.json()["name"] == "Salary+" and upd.json()["endAge"] == 55 and upd.json()["realGrowthRate"] == 0.01

    assert (await auth_client.delete(f"{FP}/plans/{plan['id']}/income-streams/{s['id']}")).status_code == 204
    assert len((await auth_client.get(f"{FP}/plans/{plan['id']}/income-streams")).json()) == 1
    assert (await auth_client.delete(f"{FP}/plans/{plan['id']}/income-streams/{s['id']}")).status_code == 404
    assert (
        await auth_client.put(f"{FP}/plans/{plan['id']}/income-streams/{uuid.uuid4()}", json=stream_body())
    ).status_code == 404


@pytest.mark.parametrize(
    "changes",
    [
        {"name": ""},
        {"amountMonthly": -1},
        {"startAge": -1},
        {"startAge": 121},
        {"endMode": "forever"},
        {"endMode": "age"},  # endAge required
        {"endMode": "age", "endAge": 50, "startAge": 50},  # end must exceed start
        {"endMode": "retirement", "endAge": 60},  # endAge only for 'age'
        {"realGrowthRate": 0.7},
        {"x": 1},
    ],
)
async def test_stream_validation_422(auth_client, changes):
    plan = await make_plan(auth_client)
    resp = await auth_client.post(f"{FP}/plans/{plan['id']}/income-streams", json=stream_body(**changes))
    assert resp.status_code == 422, resp.text


async def test_stream_cap_409(auth_client, monkeypatch):
    plan = await make_plan(auth_client)
    monkeypatch.setattr(get_settings(), "fp_max_streams_per_plan", 1)
    await add_stream(auth_client, plan["id"])
    assert (
        await auth_client.post(f"{FP}/plans/{plan['id']}/income-streams", json=stream_body())
    ).status_code == 409


# ── plan expenses ──────────────────────────────────────────────────────────


async def test_adhoc_plan_expense_crud(auth_client):
    plan = await make_plan(auth_client)
    url = f"{FP}/plans/{plan['id']}/expenses"
    created = await auth_client.post(url, json={**expense_body(name="Wedding", kind="one_time", endYear=None, frequency=None, startYear=2030), "enabled": False})
    assert created.status_code == 201
    exp = created.json()
    assert exp["sourceExpenseId"] is None and exp["enabled"] is False and exp["outOfSync"] is False

    upd = await auth_client.put(f"{url}/{exp['id']}", json={**expense_body(name="Wedding", kind="one_time", endYear=None, frequency=None, startYear=2031, amount=1), "enabled": True})
    assert upd.status_code == 200 and upd.json()["startYear"] == 2031 and upd.json()["enabled"] is True

    assert len((await auth_client.get(url)).json()) == 1
    assert (await auth_client.delete(f"{url}/{exp['id']}")).status_code == 204
    assert (await auth_client.delete(f"{url}/{exp['id']}")).status_code == 404
    assert (await auth_client.put(f"{url}/{uuid.uuid4()}", json=expense_body())).status_code == 404

    bad = await auth_client.post(url, json=expense_body(amount=-1))
    assert bad.status_code == 422


async def test_expense_cap_409(auth_client, monkeypatch):
    plan = await make_plan(auth_client)
    monkeypatch.setattr(get_settings(), "fp_max_expenses_per_plan", 1)
    url = f"{FP}/plans/{plan['id']}/expenses"
    assert (await auth_client.post(url, json=expense_body())).status_code == 201
    assert (await auth_client.post(url, json=expense_body())).status_code == 409


async def test_from_template_snapshot_edit_isolation_resync_and_delete(auth_client):
    plan = await make_plan(auth_client)
    tpl = await add_template(auth_client, name="University", amount=400000)
    url = f"{FP}/plans/{plan['id']}/expenses"

    snap = await auth_client.post(f"{url}/from-template", json={"templateId": tpl["id"]})
    assert snap.status_code == 201
    exp = snap.json()
    assert exp["sourceExpenseId"] == tpl["id"] and exp["amount"] == 400000.0 and exp["outOfSync"] is False and exp["syncedAt"]

    dup = await auth_client.post(f"{url}/from-template", json={"templateId": tpl["id"]})
    assert dup.status_code == 409 and exp["id"] in dup.json()["detail"]

    # editing the template NEVER changes the snapshot ...
    await auth_client.put(f"{FP}/expense-templates/{tpl['id']}", json=expense_body(name="University", amount=999000))
    listed = (await auth_client.get(url)).json()[0]
    assert listed["amount"] == 400000.0 and listed["outOfSync"] is True  # ... but it is flagged

    # re-sync requires explicit confirmation
    assert (await auth_client.post(f"{url}/{exp['id']}/resync", json={"confirm": False})).status_code == 422
    assert (await auth_client.post(f"{url}/{exp['id']}/resync", json={})).status_code == 422
    synced = await auth_client.post(f"{url}/{exp['id']}/resync", json={"confirm": True})
    assert synced.status_code == 200 and synced.json()["amount"] == 999000.0 and synced.json()["outOfSync"] is False

    # deleting the template leaves the plan snapshot intact (source id nulled)
    assert (await auth_client.delete(f"{FP}/expense-templates/{tpl['id']}")).status_code == 204
    after = (await auth_client.get(url)).json()[0]
    assert after["sourceExpenseId"] is None and after["amount"] == 999000.0 and after["outOfSync"] is False
    gone = await auth_client.post(f"{url}/{exp['id']}/resync", json={"confirm": True})
    assert gone.status_code == 400  # no source any more


async def test_resync_never_reads_another_users_template(auth_client, auth_client_b, db_session):
    """Defence in depth: even if a snapshot's source id pointed at a template
    owned by someone else, resync reports the source as missing (404)."""
    from sqlalchemy import update

    from app.models.fp_plan_expense import FpPlanExpense

    plan = await make_plan(auth_client)
    mine = await add_template(auth_client)
    foreign = await add_template(auth_client_b, name="B's template", amount=1)
    url = f"{FP}/plans/{plan['id']}/expenses"
    exp = (await auth_client.post(f"{url}/from-template", json={"templateId": mine["id"]})).json()

    await db_session.execute(
        update(FpPlanExpense)
        .where(FpPlanExpense.id == uuid.UUID(exp["id"]))
        .values(source_expense_id=uuid.UUID(foreign["id"]))
    )
    await db_session.commit()

    resp = await auth_client.post(f"{url}/{exp['id']}/resync", json={"confirm": True})
    assert resp.status_code == 404
    assert (await auth_client.get(url)).json()[0]["amount"] == 400000.0  # unchanged


async def test_from_template_unknown_template_404_and_cap(auth_client, monkeypatch):
    plan = await make_plan(auth_client)
    url = f"{FP}/plans/{plan['id']}/expenses/from-template"
    assert (await auth_client.post(url, json={"templateId": str(uuid.uuid4())})).status_code == 404
    tpl = await add_template(auth_client)
    monkeypatch.setattr(get_settings(), "fp_max_expenses_per_plan", 0)
    assert (await auth_client.post(url, json={"templateId": tpl["id"]})).status_code == 409


async def test_copy_from_plan_skips_duplicates_and_supports_selection(auth_client):
    src = await make_plan(auth_client, name="Src")
    dst = await make_plan(auth_client, name="Dst")
    t1 = await add_template(auth_client, name="T1")
    t2 = await add_template(auth_client, name="T2")
    for t in (t1, t2):
        await auth_client.post(f"{FP}/plans/{src['id']}/expenses/from-template", json={"templateId": t["id"]})
    adhoc = (await auth_client.post(f"{FP}/plans/{src['id']}/expenses", json=expense_body(name="Adhoc"))).json()
    # destination already has T1
    await auth_client.post(f"{FP}/plans/{dst['id']}/expenses/from-template", json={"templateId": t1["id"]})

    url = f"{FP}/plans/{dst['id']}/expenses/copy-from-plan"
    only = await auth_client.post(url, json={"sourcePlanId": src["id"], "expenseIds": [adhoc["id"]]})
    assert only.json() == {"created": 1, "skipped": 0}

    everything = await auth_client.post(url, json={"sourcePlanId": src["id"]})
    assert everything.json() == {"created": 2, "skipped": 1}  # T2 + adhoc copy; T1 skipped... adhoc has no source
    again = await auth_client.post(url, json={"sourcePlanId": src["id"]})
    assert again.json()["created"] == 1 and again.json()["skipped"] == 2  # ad-hoc rows are never deduplicated

    total = (await auth_client.get(f"{FP}/plans/{dst['id']}/expenses")).json()
    copied_sources = [e["sourceExpenseId"] for e in total if e["sourceExpenseId"]]
    assert sorted(copied_sources) == sorted([t1["id"], t2["id"]])


async def test_copy_from_plan_validation(auth_client, monkeypatch):
    a = await make_plan(auth_client)
    b = await make_plan(auth_client)
    url = f"{FP}/plans/{b['id']}/expenses/copy-from-plan"
    assert (await auth_client.post(url, json={"sourcePlanId": b["id"]})).status_code == 400  # same plan
    assert (await auth_client.post(url, json={"sourcePlanId": str(uuid.uuid4())})).status_code == 404
    assert (
        await auth_client.post(url, json={"sourcePlanId": a["id"], "expenseIds": [str(uuid.uuid4())]})
    ).status_code == 404
    exp = (await auth_client.post(f"{FP}/plans/{a['id']}/expenses", json=expense_body())).json()
    monkeypatch.setattr(get_settings(), "fp_max_expenses_per_plan", 0)
    assert (await auth_client.post(url, json={"sourcePlanId": a["id"]})).status_code == 409
    assert exp["id"]
