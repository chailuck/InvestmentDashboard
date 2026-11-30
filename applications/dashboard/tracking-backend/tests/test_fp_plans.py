"""Plan CRUD, optimistic concurrency, copy, type rules, caps and validation."""

from __future__ import annotations

import uuid

import pytest

from app.core.config import get_settings
from app.models.item_type import SYSTEM_ITEM_TYPE_IDS

from .fp_helpers import (
    FP,
    TR,
    add_item,
    add_scenario,
    add_stream,
    add_template,
    asset_body,
    liability_body,
    make_plan,
    plan_body,
)

PROPERTY_ID = SYSTEM_ITEM_TYPE_IDS["Property"]


async def test_create_plan_returns_detail_with_seeded_type_rules(auth_client):
    plan = await make_plan(auth_client, name="Retire at 60", currentLivingExpenseMonthly=60000)
    assert plan["name"] == "Retire at 60" and plan["rowVersion"] == 1 and plan["trackingSetId"] is None
    assert plan["effectiveTargetMonthlyIncome"] == 42000.0  # 60,000 * 0.70
    assert plan["counts"] == {"items": 0, "streams": 0, "expenses": 0, "scenarios": 0}
    rules = {r["label"]: r["included"] for r in plan["typeRules"]}
    assert rules["Property"] is False  # Property excluded by default
    assert all(v for label, v in rules.items() if label != "Property")
    assert len(rules) >= 7
    assert isinstance(plan["inflationRate"], float)  # JSON number, not string


async def test_effective_target_modes(auth_client):
    explicit = await make_plan(auth_client, targetMonthlyIncome=33000)
    assert explicit["effectiveTargetMonthlyIncome"] == 33000.0
    fixed = await make_plan(auth_client, retirementExpenseMode="amount", retirementExpenseAmountMonthly=25000)
    assert fixed["effectiveTargetMonthlyIncome"] == 25000.0


async def test_property_rule_is_capability_driven_not_label_driven(auth_client, admin_client):
    created = await admin_client.post(
        f"{TR}/item-types", json={"label": f"Land-{uuid.uuid4().hex[:6]}", "capabilities": ["counts_as_property"]}
    )
    assert created.status_code == 201, created.text
    type_id = created.json()["id"]
    try:
        plan = await make_plan(auth_client)
        rules = {r["itemTypeId"]: r["included"] for r in plan["typeRules"]}
        assert rules[type_id] is False  # custom label, same capability -> excluded
        assert rules[PROPERTY_ID] is False
    finally:
        assert (await admin_client.delete(f"{TR}/item-types/{type_id}")).status_code == 204


async def test_get_list_and_pagination(auth_client, auth_client_b):
    for i in range(3):
        await make_plan(auth_client, name=f"P{i}")
    await make_plan(auth_client_b, name="B-plan")
    page = (await auth_client.get(f"{FP}/plans?limit=2")).json()
    assert page["total"] == 3 and len(page["items"]) == 2 and page["limit"] == 2 and page["offset"] == 0
    assert {"id", "name", "retirementAge", "lifespanAge", "rowVersion", "updatedAt"} <= page["items"][0].keys()
    assert len((await auth_client.get(f"{FP}/plans?limit=2&offset=2")).json()["items"]) == 1
    assert (await auth_client.get(f"{FP}/plans?limit=0")).status_code == 422

    one = (await auth_client.get(f"{FP}/plans/{page['items'][0]['id']}")).json()
    assert "counts" in one and "typeRules" in one


async def test_duplicate_name_and_plan_cap_conflict(auth_client, monkeypatch):
    await make_plan(auth_client, name="Same")
    dup = await auth_client.post(f"{FP}/plans", json=plan_body(name="Same"))
    assert dup.status_code == 409 and "already exists" in dup.json()["detail"]

    monkeypatch.setattr(get_settings(), "fp_max_plans", 1)
    over = await auth_client.post(f"{FP}/plans", json=plan_body())
    assert over.status_code == 409 and "limit" in over.json()["detail"]


@pytest.mark.parametrize(
    "changes",
    [
        {"name": " "},
        {"retirementAge": 17},
        {"retirementAge": 101},
        {"lifespanAge": 29},
        {"lifespanAge": 121},
        {"retirementAge": 60, "lifespanAge": 60},  # lifespan must exceed retirement
        {"retirementAge": 70, "lifespanAge": 65},
        {"inflationRate": 0.31},
        {"inflationRate": -0.06},
        {"defaultReturnRate": 1.5},
        {"defaultReturnRate": -0.6},
        {"currentLivingExpenseMonthly": -1},
        {"retirementExpenseRatio": 5.5},
        {"retirementExpenseMode": "percent"},
        {"targetMonthlyIncome": -5},
        {"description": "d" * 5001},
        {"bogus": 1},
    ],
)
async def test_plan_validation_422(auth_client, changes):
    resp = await auth_client.post(f"{FP}/plans", json=plan_body(**changes))
    assert resp.status_code == 422, resp.text


async def test_amount_mode_requires_amount_400(auth_client):
    resp = await auth_client.post(f"{FP}/plans", json=plan_body(retirementExpenseMode="amount"))
    assert resp.status_code == 400
    plan = await make_plan(auth_client)
    upd = await auth_client.put(
        f"{FP}/plans/{plan['id']}",
        json={**plan_body(retirementExpenseMode="amount"), "rowVersion": plan["rowVersion"]},
    )
    assert upd.status_code == 400


async def test_update_bumps_row_version_and_detects_stale_writes(auth_client):
    plan = await make_plan(auth_client, name="Orig")
    body = {**plan_body(name="Renamed", retirementAge=58), "rowVersion": 1}
    upd = await auth_client.put(f"{FP}/plans/{plan['id']}", json=body)
    assert upd.status_code == 200
    assert upd.json()["rowVersion"] == 2 and upd.json()["name"] == "Renamed" and upd.json()["retirementAge"] == 58

    stale = await auth_client.put(f"{FP}/plans/{plan['id']}", json=body)  # rowVersion 1 again
    assert stale.status_code == 409 and "rowVersion" in stale.json()["detail"]
    assert (await auth_client.put(f"{FP}/plans/{plan['id']}", json=plan_body())).status_code == 422  # missing rowVersion


async def test_update_name_clash_409(auth_client):
    await make_plan(auth_client, name="Taken")
    other = await make_plan(auth_client, name="Other")
    resp = await auth_client.put(
        f"{FP}/plans/{other['id']}", json={**plan_body(name="Taken"), "rowVersion": other["rowVersion"]}
    )
    assert resp.status_code == 409


async def test_delete_cascades_children_and_leaves_other_plans(auth_client):
    a = await make_plan(auth_client)
    b = await make_plan(auth_client)
    await add_item(auth_client, a["id"])
    await add_stream(auth_client, a["id"])
    await add_scenario(auth_client, a["id"])
    await add_item(auth_client, b["id"])
    assert (await auth_client.delete(f"{FP}/plans/{a['id']}")).status_code == 204
    assert (await auth_client.get(f"{FP}/plans/{a['id']}")).status_code == 404
    assert (await auth_client.get(f"{FP}/plans/{a['id']}/items")).status_code == 404
    assert len((await auth_client.get(f"{FP}/plans/{b['id']}/items")).json()) == 1


async def test_unknown_plan_is_404(auth_client):
    missing = uuid.uuid4()
    for method, path in [("get", ""), ("delete", ""), ("get", "/items"), ("get", "/type-rules")]:
        assert (await getattr(auth_client, method)(f"{FP}/plans/{missing}{path}")).status_code == 404


# ── copy ───────────────────────────────────────────────────────────────────


async def test_copy_plan_deep_copies_everything_and_remaps_scenario_ids(auth_client):
    plan = await make_plan(auth_client, name="Source")
    loan = await add_item(auth_client, plan["id"], **liability_body(name="Mortgage"))
    fund = await add_item(auth_client, plan["id"], **asset_body(name="Fund"))
    await add_stream(auth_client, plan["id"])
    tpl = await add_template(auth_client, name="Uni")
    snap = (
        await auth_client.post(f"{FP}/plans/{plan['id']}/expenses/from-template", json={"templateId": tpl["id"]})
    ).json()
    scenario = await add_scenario(
        auth_client,
        plan["id"],
        {
            "retirementAge": 57,
            "cashFlow": {"extraMonthlyDebtPayment": [{"planItemId": loan["id"], "amount": 1000}]},
            "investmentReturn": {"itemReturns": [{"planItemId": fund["id"], "returnRate": 0.07}]},
        },
    )

    copy = await auth_client.post(f"{FP}/plans/{plan['id']}/copy", json={})
    assert copy.status_code == 201
    new = copy.json()
    assert new["id"] != plan["id"] and new["name"] == "Source (copy)" and new["rowVersion"] == 1
    assert new["counts"] == {"items": 2, "streams": 1, "expenses": 1, "scenarios": 1}
    assert {r["itemTypeId"]: r["included"] for r in new["typeRules"]} == {
        r["itemTypeId"]: r["included"] for r in plan["typeRules"]
    }

    new_items = (await auth_client.get(f"{FP}/plans/{new['id']}/items")).json()
    old_ids = {loan["id"], fund["id"]}
    assert {i["id"] for i in new_items}.isdisjoint(old_ids)
    new_by_name = {i["name"]: i["id"] for i in new_items}

    new_exp = (await auth_client.get(f"{FP}/plans/{new['id']}/expenses")).json()
    assert new_exp[0]["sourceExpenseId"] == tpl["id"] and new_exp[0]["id"] != snap["id"]

    new_scn = (await auth_client.get(f"{FP}/plans/{new['id']}/scenarios")).json()[0]
    assert new_scn["id"] != scenario["id"] and new_scn["name"] == scenario["name"]
    assert new_scn["overrides"]["cashFlow"]["extraMonthlyDebtPayment"][0]["planItemId"] == new_by_name["Mortgage"]
    assert new_scn["overrides"]["investmentReturn"]["itemReturns"][0]["planItemId"] == new_by_name["Fund"]
    assert new_scn["hasMissingItemRefs"] is False

    # the source is untouched
    old_scn = (await auth_client.get(f"{FP}/plans/{plan['id']}/scenarios")).json()[0]
    assert old_scn["overrides"]["cashFlow"]["extraMonthlyDebtPayment"][0]["planItemId"] == loan["id"]


async def test_copy_naming_suffix_explicit_name_and_options(auth_client, monkeypatch):
    plan = await make_plan(auth_client, name="Base")
    await add_scenario(auth_client, plan["id"])
    first = (await auth_client.post(f"{FP}/plans/{plan['id']}/copy", json={})).json()
    second = (await auth_client.post(f"{FP}/plans/{plan['id']}/copy", json={})).json()
    assert (first["name"], second["name"]) == ("Base (copy)", "Base (copy) 2")

    named = await auth_client.post(f"{FP}/plans/{plan['id']}/copy", json={"name": "Mine", "includeScenarios": False})
    assert named.status_code == 201 and named.json()["counts"]["scenarios"] == 0
    clash = await auth_client.post(f"{FP}/plans/{plan['id']}/copy", json={"name": "Mine"})
    assert clash.status_code == 409

    # a copy with no body at all is accepted
    assert (await auth_client.post(f"{FP}/plans/{plan['id']}/copy")).status_code == 201

    monkeypatch.setattr(get_settings(), "fp_max_plans", 1)
    assert (await auth_client.post(f"{FP}/plans/{plan['id']}/copy", json={})).status_code == 409


async def test_copy_preserves_frozen_tracking_links(auth_client):
    from .fp_helpers import tracked_set

    set_id, ids = await tracked_set(auth_client, [("Bank", "Bank account", 100000, False)])
    plan = await make_plan(auth_client)
    imp = await auth_client.post(
        f"{FP}/plans/{plan['id']}/items/import-tracking-set", json={"trackingSetId": set_id, "mode": "frozen"}
    )
    assert imp.status_code == 200
    new = (await auth_client.post(f"{FP}/plans/{plan['id']}/copy", json={})).json()
    item = (await auth_client.get(f"{FP}/plans/{new['id']}/items")).json()[0]
    assert item["trackingItemId"] == ids["Bank"] and item["isFrozen"] is True and item["valueSource"] == "frozen"


# ── type rules ─────────────────────────────────────────────────────────────


async def test_type_rules_get_and_bulk_put(auth_client):
    plan = await make_plan(auth_client)
    rules = (await auth_client.get(f"{FP}/plans/{plan['id']}/type-rules")).json()
    assert {"itemTypeId", "label", "slug", "countsAsProperty", "included"} <= rules[0].keys()
    by_label = {r["label"]: r for r in rules}
    assert by_label["Property"]["countsAsProperty"] is True and by_label["Property"]["included"] is False

    bank = SYSTEM_ITEM_TYPE_IDS["Bank account"]
    put = await auth_client.put(
        f"{FP}/plans/{plan['id']}/type-rules",
        json={"rules": [{"itemTypeId": PROPERTY_ID, "included": True}, {"itemTypeId": bank, "included": False}]},
    )
    assert put.status_code == 200
    after = {r["label"]: r["included"] for r in put.json()}
    assert after["Property"] is True and after["Bank account"] is False
    detail = (await auth_client.get(f"{FP}/plans/{plan['id']}")).json()
    assert {r["label"]: r["included"] for r in detail["typeRules"]}["Bank account"] is False

    again = await auth_client.put(
        f"{FP}/plans/{plan['id']}/type-rules", json={"rules": [{"itemTypeId": bank, "included": True}] * 2}
    )
    assert again.status_code == 200  # duplicates collapse (last wins)


async def test_type_rules_validation(auth_client):
    plan = await make_plan(auth_client)
    unknown = await auth_client.put(
        f"{FP}/plans/{plan['id']}/type-rules", json={"rules": [{"itemTypeId": str(uuid.uuid4()), "included": True}]}
    )
    assert unknown.status_code == 404
    too_many = await auth_client.put(
        f"{FP}/plans/{plan['id']}/type-rules",
        json={"rules": [{"itemTypeId": str(uuid.uuid4()), "included": True}] * 101},
    )
    assert too_many.status_code == 422
    empty = await auth_client.put(f"{FP}/plans/{plan['id']}/type-rules", json={"rules": []})
    assert empty.status_code == 200
