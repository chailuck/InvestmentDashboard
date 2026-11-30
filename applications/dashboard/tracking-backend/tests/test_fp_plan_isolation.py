"""Plan A / plan B isolation (design section 9): whatever happens to one plan
never alters another plan's rows or projection."""

from __future__ import annotations

from .fp_helpers import (
    FP,
    add_item,
    add_scenario,
    add_stream,
    add_template,
    expense_body,
    liability_body,
    make_plan,
    tracked_set,
)

AS_OF = "2026-01-01"


async def _dob(client):
    assert (await client.put(f"{FP}/profile", json={"dateOfBirth": "1976-01-01"})).status_code == 200


async def _populate(client, name: str) -> dict:
    plan = await make_plan(
        client, name=name, retirementAge=60, lifespanAge=90, retirementExpenseMode="amount",
        retirementExpenseAmountMonthly=40000, currentLivingExpenseMonthly=50000,
    )
    pid = plan["id"]
    loan = await add_item(client, pid, **liability_body(name="Loan", amount=500000, monthlyPayment=5000))
    await add_item(client, pid, name="Fund", amount=3000000, returnRate=0.05)
    await add_stream(client, pid, name="Job", amountMonthly=90000)
    await client.post(f"{FP}/plans/{pid}/expenses", json=expense_body(name="Uni"))
    await add_scenario(
        client, pid, {"retirementAge": 58, "cashFlow": {"extraMonthlyDebtPayment": [{"planItemId": loan["id"], "amount": 500}]}}
    )
    return plan


async def _capture(client, pid: str) -> dict:
    out = {"plan": (await client.get(f"{FP}/plans/{pid}")).json()}
    for part in ("items", "income-streams", "expenses", "scenarios", "type-rules"):
        out[part] = (await client.get(f"{FP}/plans/{pid}/{part}")).json()
    proj = await client.post(f"{FP}/plans/{pid}/projection", json={"asOfDate": AS_OF})
    out["projection"] = proj.json()
    return out


async def test_editing_plan_a_never_changes_plan_b(auth_client):
    await _dob(auth_client)
    a = await _populate(auth_client, "A")
    b = await _populate(auth_client, "B")
    before = await _capture(auth_client, b["id"])
    assert before["projection"]["summary"]["netWorthNow"] > 0

    pid = a["id"]
    # assumptions
    upd = await auth_client.put(
        f"{FP}/plans/{pid}", json={**{k: v for k, v in a.items() if k in ("name", "description", "retirementAge", "lifespanAge")},
                                    "retirementAge": 55, "lifespanAge": 95, "inflationRate": 0.05, "defaultReturnRate": 0.01,
                                    "currentLivingExpenseMonthly": 1, "rowVersion": a["rowVersion"]}
    )
    assert upd.status_code == 200
    # every child type
    items = (await auth_client.get(f"{FP}/plans/{pid}/items")).json()
    for item in items:
        assert (await auth_client.delete(f"{FP}/plans/{pid}/items/{item['id']}")).status_code == 204
    await add_item(auth_client, pid, name="New", amount=5)
    stream = (await auth_client.get(f"{FP}/plans/{pid}/income-streams")).json()[0]
    await auth_client.put(f"{FP}/plans/{pid}/income-streams/{stream['id']}", json={"name": "x", "amountMonthly": 1})
    for exp in (await auth_client.get(f"{FP}/plans/{pid}/expenses")).json():
        await auth_client.delete(f"{FP}/plans/{pid}/expenses/{exp['id']}")
    tpl = await add_template(auth_client, name="Fresh")
    await auth_client.post(f"{FP}/plans/{pid}/expenses/from-template", json={"templateId": tpl["id"]})
    for scn in (await auth_client.get(f"{FP}/plans/{pid}/scenarios")).json():
        await auth_client.delete(f"{FP}/plans/{pid}/scenarios/{scn['id']}")
    await auth_client.put(f"{FP}/plans/{pid}/type-rules", json={"rules": []})
    await auth_client.post(f"{FP}/plans/{pid}/solve", json={"lever": "extra_monthly_savings", "saveAsScenario": {"name": "S"}, "params": {"asOfDate": AS_OF}})
    await auth_client.post(f"{FP}/plans/{pid}/items/refresh")

    assert await _capture(auth_client, b["id"]) == before  # byte-identical


async def test_copy_then_mutate_each_side_independently(auth_client):
    await _dob(auth_client)
    a = await _populate(auth_client, "Orig")
    copy = (await auth_client.post(f"{FP}/plans/{a['id']}/copy", json={})).json()
    a_before = await _capture(auth_client, a["id"])
    copy_before = await _capture(auth_client, copy["id"])

    # mutate the copy -> original unchanged
    for item in (await auth_client.get(f"{FP}/plans/{copy['id']}/items")).json():
        await auth_client.delete(f"{FP}/plans/{copy['id']}/items/{item['id']}")
    await add_stream(auth_client, copy["id"], name="Extra")
    assert await _capture(auth_client, a["id"]) == a_before

    # mutate the original -> copy unchanged
    copy_after_first = await _capture(auth_client, copy["id"])
    await add_item(auth_client, a["id"], name="Original-only", amount=777)
    await auth_client.post(f"{FP}/plans/{a['id']}/scenarios", json={"name": "only-original", "overrides": {}})
    assert await _capture(auth_client, copy["id"]) == copy_after_first
    assert copy_before != copy_after_first  # (sanity: the copy really did change)


async def test_deleting_plan_a_leaves_plan_b_intact(auth_client):
    await _dob(auth_client)
    a = await _populate(auth_client, "Doomed")
    b = await _populate(auth_client, "Survivor")
    before = await _capture(auth_client, b["id"])
    assert (await auth_client.delete(f"{FP}/plans/{a['id']}")).status_code == 204
    assert await _capture(auth_client, b["id"]) == before


async def test_scenario_application_and_solving_leave_the_plan_rows_unchanged(auth_client):
    await _dob(auth_client)
    a = await _populate(auth_client, "Whatif")
    before = await _capture(auth_client, a["id"])
    scn = (await auth_client.get(f"{FP}/plans/{a['id']}/scenarios")).json()[0]

    for _ in range(2):
        await auth_client.post(f"{FP}/plans/{a['id']}/projection", json={"scenarioId": scn["id"], "asOfDate": AS_OF})
        await auth_client.post(f"{FP}/plans/{a['id']}/projection", json={"overrides": {"retirementAge": 65}, "asOfDate": AS_OF})
        await auth_client.post(f"{FP}/plans/{a['id']}/compare", json={"scenarioIds": [scn["id"]], "asOfDate": AS_OF})
        for lever in ("retirement_age", "extra_monthly_savings", "income_increase", "max_sustainable_income", "required_return"):
            await auth_client.post(f"{FP}/plans/{a['id']}/solve", json={"lever": lever, "baseScenarioId": scn["id"], "params": {"asOfDate": AS_OF}})
    assert await _capture(auth_client, a["id"]) == before


async def test_template_edits_leave_plan_snapshots_unchanged(auth_client):
    await _dob(auth_client)
    plan = await make_plan(auth_client)
    tpl = await add_template(auth_client, name="Shared", amount=1000)
    other = await make_plan(auth_client)
    for p in (plan, other):
        await auth_client.post(f"{FP}/plans/{p['id']}/expenses/from-template", json={"templateId": tpl["id"]})
    snap = [(await auth_client.get(f"{FP}/plans/{p['id']}/expenses")).json() for p in (plan, other)]
    await auth_client.put(f"{FP}/expense-templates/{tpl['id']}", json=expense_body(name="Shared", amount=999999))
    after = [(await auth_client.get(f"{FP}/plans/{p['id']}/expenses")).json() for p in (plan, other)]
    for old, new in zip(snap, after):
        assert old[0]["amount"] == new[0]["amount"] == 1000.0
        assert new[0]["outOfSync"] is True


async def test_two_plans_importing_the_same_tracker_set_stay_independent(auth_client):
    await _dob(auth_client)
    set_id, ids = await tracked_set(auth_client, [("Bank", "Bank account", 1000, False)])
    p1, p2 = await make_plan(auth_client), await make_plan(auth_client)
    for p in (p1, p2):
        await auth_client.post(f"{FP}/plans/{p['id']}/items/import-tracking-set", json={"trackingSetId": set_id})
    i1 = (await auth_client.get(f"{FP}/plans/{p1['id']}/items")).json()[0]
    i2 = (await auth_client.get(f"{FP}/plans/{p2['id']}/items")).json()[0]
    assert i1["id"] != i2["id"] and i1["trackingItemId"] == i2["trackingItemId"] == ids["Bank"]
    await auth_client.post(f"{FP}/plans/{p1['id']}/items/{i1['id']}/freeze")
    assert (await auth_client.get(f"{FP}/plans/{p2['id']}/items")).json()[0]["isFrozen"] is False
