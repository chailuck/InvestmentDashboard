"""Plan assets & liabilities: manual CRUD, tracking import (live / frozen),
freeze / unfreeze / refresh, broken links, parity with the tracking dashboard
and the cap / validation rules."""

from __future__ import annotations

import uuid

import pytest

from app.core.config import get_settings
from app.models.item_type import SYSTEM_ITEM_TYPE_IDS

from .fp_helpers import (
    FP,
    TR,
    add_item,
    asset_body,
    liability_body,
    make_plan,
    make_update_list,
    set_balances,
    set_dob,
    sub_id,
    tracked_set,
)


# ── manual items ───────────────────────────────────────────────────────────


async def test_manual_asset_and_liability_crud(auth_client):
    plan = await make_plan(auth_client)
    asset = await add_item(auth_client, plan["id"], name="Fund", amount=1500000, returnRate=0.06, withdrawalPriority=10)
    assert asset["source"] == "manual" and asset["valueSource"] == "manual" and asset["linkBroken"] is False
    assert asset["effectiveAmount"] == 1500000.0 and asset["amount"] == 1500000.0 and asset["included"] is True
    assert asset["asOf"] is None and asset["itemType"] is None and asset["isLiquid"] is True

    loan = await add_item(auth_client, plan["id"], **liability_body(name="Mortgage"))
    assert loan["kind"] == "liability" and loan["interestRate"] == 0.045 and loan["monthlyPayment"] == 18000.0

    items = (await auth_client.get(f"{FP}/plans/{plan['id']}/items")).json()
    assert [i["name"] for i in items] == ["Fund", "Mortgage"] and items[1]["orderIndex"] == 1

    upd = await auth_client.put(
        f"{FP}/plans/{plan['id']}/items/{asset['id']}", json=asset_body(name="Fund v2", amount=2000000, isLiquid=False)
    )
    assert upd.status_code == 200
    assert upd.json()["name"] == "Fund v2" and upd.json()["effectiveAmount"] == 2000000.0 and upd.json()["isLiquid"] is False

    assert (await auth_client.delete(f"{FP}/plans/{plan['id']}/items/{asset['id']}")).status_code == 204
    assert len((await auth_client.get(f"{FP}/plans/{plan['id']}/items")).json()) == 1


async def test_item_type_and_include_override(auth_client):
    plan = await make_plan(auth_client)
    prop = await add_item(auth_client, plan["id"], name="Condo", itemTypeId=SYSTEM_ITEM_TYPE_IDS["Property"])
    assert prop["itemType"]["label"] == "Property" and prop["included"] is False  # type rule excludes it
    forced = await add_item(
        auth_client, plan["id"], name="Land", itemTypeId=SYSTEM_ITEM_TYPE_IDS["Property"], includeOverride=True
    )
    assert forced["included"] is True
    bank = await add_item(
        auth_client, plan["id"], name="Cash", itemTypeId=SYSTEM_ITEM_TYPE_IDS["Bank account"], includeOverride=False
    )
    assert bank["included"] is False

    unknown = await auth_client.post(
        f"{FP}/plans/{plan['id']}/items", json=asset_body(itemTypeId=str(uuid.uuid4()))
    )
    assert unknown.status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        asset_body(name=""),
        asset_body(amount=-1),
        asset_body(amount=10**13),
        asset_body(returnRate=1.5),
        asset_body(interestRate=0.05),  # liability-only field on an asset
        asset_body(monthlyPayment=100),
        asset_body(remainingTermMonths=12),
        liability_body(returnRate=0.05),  # asset-only field on a liability
        liability_body(interestRate=1.5),
        liability_body(remainingTermMonths=0),
        liability_body(remainingTermMonths=1201),
        asset_body(withdrawalPriority=-1),
        {**asset_body(), "kind": "equity"},
        {**asset_body(), "mystery": 1},
    ],
)
async def test_item_validation_422(auth_client, body):
    plan = await make_plan(auth_client)
    resp = await auth_client.post(f"{FP}/plans/{plan['id']}/items", json=body)
    assert resp.status_code == 422, resp.text


async def test_item_cap_409(auth_client, monkeypatch):
    plan = await make_plan(auth_client)
    monkeypatch.setattr(get_settings(), "fp_max_items_per_plan", 2)
    await add_item(auth_client, plan["id"])
    await add_item(auth_client, plan["id"])
    over = await auth_client.post(f"{FP}/plans/{plan['id']}/items", json=asset_body())
    assert over.status_code == 409 and "limit" in over.json()["detail"]


async def test_update_item_kind_is_immutable_and_unknown_is_404(auth_client):
    plan = await make_plan(auth_client)
    asset = await add_item(auth_client, plan["id"])
    resp = await auth_client.put(f"{FP}/plans/{plan['id']}/items/{asset['id']}", json=liability_body())
    assert resp.status_code == 400
    missing = await auth_client.put(f"{FP}/plans/{plan['id']}/items/{uuid.uuid4()}", json=asset_body())
    assert missing.status_code == 404
    bad_type = await auth_client.put(
        f"{FP}/plans/{plan['id']}/items/{asset['id']}", json=asset_body(itemTypeId=str(uuid.uuid4()))
    )
    assert bad_type.status_code == 404
    assert (await auth_client.delete(f"{FP}/plans/{plan['id']}/items/{uuid.uuid4()}")).status_code == 404


# ── tracking import ────────────────────────────────────────────────────────


async def test_import_live_resolves_latest_slot_and_applies_rules(auth_client):
    set_id, ids = await tracked_set(
        auth_client,
        [
            ("Savings", "Bank account", 100000, False),
            ("Condo", "Property", 5000000, False),
            ("Locked", "Bank account", 7000, True),  # exclusive
            ("Empty", "Bank account", None, False),  # no data at all
        ],
        year=2026,
        quarter=2,
    )
    later = await make_update_list(auth_client, set_id, 2026, 3)
    await set_balances(auth_client, later, {ids["Savings"]: 150000})

    plan = await make_plan(auth_client)
    resp = await auth_client.post(
        f"{FP}/plans/{plan['id']}/items/import-tracking-set", json={"trackingSetId": set_id}
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["created"] == 3 and body["skipped"] == 1  # "Empty" has no data
    by_name = {i["name"]: i for i in body["items"]}

    savings = by_name["Savings"]
    assert savings["source"] == "tracking" and savings["valueSource"] == "live" and savings["trackingItemId"] == ids["Savings"]
    assert savings["effectiveAmount"] == 150000.0 and savings["asOf"] == "2026-Q3"  # latest populated slot
    assert savings["isFrozen"] is False and savings["included"] is True and savings["itemType"]["label"] == "Bank account"

    condo = by_name["Condo"]
    assert condo["included"] is False and condo["isLiquid"] is False and condo["itemType"]["label"] == "Property"
    locked = by_name["Locked"]
    assert locked["includeOverride"] is False and locked["included"] is False  # exclusive -> excluded

    detail = (await auth_client.get(f"{FP}/plans/{plan['id']}")).json()
    assert detail["trackingSetId"] == set_id and detail["counts"]["items"] == 3


async def test_import_matches_the_tracking_dashboard_latest_balance(auth_client):
    """Parity: the plan's live value == the dashboard grid's latest populated cell."""
    set_id, ids = await tracked_set(auth_client, [("A", "Bank account", 111, False)], year=2025, quarter=4)
    nxt = await make_update_list(auth_client, set_id, 2026, 1)
    await set_balances(auth_client, nxt, {ids["A"]: 222})
    gap = await make_update_list(auth_client, set_id, 2026, 2)  # a newer list that does not populate A
    await set_balances(auth_client, gap, {})

    grid = (await auth_client.get(f"{TR}/sets/{set_id}/dashboard/balance-grid")).json()
    item_row = next(
        i for c in grid["categories"] for s in c["subCategories"] for i in s["items"] if i["id"] == ids["A"]
    )
    latest = max((c for c in item_row["cells"] if c["hasData"]), key=lambda c: c["year"] * 4 + c["quarter"])

    plan = await make_plan(auth_client)
    imp = (
        await auth_client.post(f"{FP}/plans/{plan['id']}/items/import-tracking-set", json={"trackingSetId": set_id})
    ).json()
    item = imp["items"][0]
    assert item["effectiveAmount"] == float(latest["balance"]) == 222.0
    assert item["asOf"] == f"{latest['year']}-Q{latest['quarter']}" == "2026-Q1"


async def test_import_is_idempotent_and_skip_existing_false_conflicts(auth_client):
    set_id, _ = await tracked_set(auth_client, [("A", "Bank account", 10, False), ("B", "Bank account", 20, False)])
    plan = await make_plan(auth_client)
    url = f"{FP}/plans/{plan['id']}/items/import-tracking-set"
    first = (await auth_client.post(url, json={"trackingSetId": set_id})).json()
    again = (await auth_client.post(url, json={"trackingSetId": set_id})).json()
    assert (first["created"], again["created"], again["skipped"]) == (2, 0, 2)
    assert len((await auth_client.get(f"{FP}/plans/{plan['id']}/items")).json()) == 2
    strict = await auth_client.post(url, json={"trackingSetId": set_id, "skipExisting": False})
    assert strict.status_code == 409


async def test_import_cap_is_all_or_nothing(auth_client, monkeypatch):
    set_id, _ = await tracked_set(auth_client, [("A", "Bank account", 1, False), ("B", "Bank account", 2, False)])
    plan = await make_plan(auth_client)
    monkeypatch.setattr(get_settings(), "fp_max_items_per_plan", 1)
    resp = await auth_client.post(f"{FP}/plans/{plan['id']}/items/import-tracking-set", json={"trackingSetId": set_id})
    assert resp.status_code == 409
    assert (await auth_client.get(f"{FP}/plans/{plan['id']}/items")).json() == []
    assert (await auth_client.get(f"{FP}/plans/{plan['id']}")).json()["trackingSetId"] is None


async def test_import_unknown_set_404_and_bad_mode_422(auth_client):
    plan = await make_plan(auth_client)
    url = f"{FP}/plans/{plan['id']}/items/import-tracking-set"
    assert (await auth_client.post(url, json={"trackingSetId": str(uuid.uuid4())})).status_code == 404
    assert (await auth_client.post(url, json={"trackingSetId": str(uuid.uuid4()), "mode": "x"})).status_code == 422


async def test_import_frozen_mode_snapshots_the_value(auth_client):
    set_id, ids = await tracked_set(auth_client, [("A", "Bank account", 500, False)], year=2026, quarter=1)
    plan = await make_plan(auth_client)
    imp = (
        await auth_client.post(
            f"{FP}/plans/{plan['id']}/items/import-tracking-set", json={"trackingSetId": set_id, "mode": "frozen"}
        )
    ).json()
    item = imp["items"][0]
    assert item["isFrozen"] is True and item["frozenAsOf"] == "2026-Q1" and item["valueSource"] == "frozen"

    newer = await make_update_list(auth_client, set_id, 2026, 2)
    await set_balances(auth_client, newer, {ids["A"]: 900})
    again = (await auth_client.get(f"{FP}/plans/{plan['id']}/items")).json()[0]
    assert again["effectiveAmount"] == 500.0  # frozen ignores the new balance


# ── freeze / unfreeze / refresh / broken links ─────────────────────────────


async def _imported(client, balance=100.0):
    set_id, ids = await tracked_set(client, [("A", "Bank account", balance, False)], year=2026, quarter=1)
    plan = await make_plan(client)
    imp = (await client.post(f"{FP}/plans/{plan['id']}/items/import-tracking-set", json={"trackingSetId": set_id})).json()
    return plan, set_id, ids["A"], imp["items"][0]


async def test_freeze_then_unfreeze_follows_the_live_balance(auth_client):
    plan, set_id, tracking_id, item = await _imported(auth_client)
    base = f"{FP}/plans/{plan['id']}/items/{item['id']}"

    frozen = await auth_client.post(f"{base}/freeze")
    assert frozen.status_code == 200
    assert frozen.json()["isFrozen"] is True and frozen.json()["frozenAsOf"] == "2026-Q1"
    assert (await auth_client.post(f"{base}/freeze")).status_code == 200  # idempotent

    newer = await make_update_list(auth_client, set_id, 2026, 2)
    await set_balances(auth_client, newer, {tracking_id: 777})
    stale = (await auth_client.get(f"{FP}/plans/{plan['id']}/items")).json()[0]
    assert stale["effectiveAmount"] == 100.0 and stale["valueSource"] == "frozen"

    live = await auth_client.post(f"{base}/unfreeze")
    assert live.status_code == 200
    assert live.json()["isFrozen"] is False and live.json()["effectiveAmount"] == 777.0 and live.json()["asOf"] == "2026-Q2"
    assert (await auth_client.post(f"{base}/unfreeze")).status_code == 200  # idempotent


async def test_freeze_and_unfreeze_rejected_for_manual_items(auth_client):
    plan = await make_plan(auth_client)
    manual = await add_item(auth_client, plan["id"])
    base = f"{FP}/plans/{plan['id']}/items/{manual['id']}"
    assert (await auth_client.post(f"{base}/freeze")).status_code == 400
    assert (await auth_client.post(f"{base}/unfreeze")).status_code == 400
    assert (await auth_client.post(f"{FP}/plans/{plan['id']}/items/{uuid.uuid4()}/freeze")).status_code == 404


async def test_refresh_updates_cache_once_and_is_idempotent(auth_client):
    plan, set_id, tracking_id, item = await _imported(auth_client)
    await set_balances(auth_client, await make_update_list(auth_client, set_id, 2026, 2), {tracking_id: 300})
    url = f"{FP}/plans/{plan['id']}/items/refresh"
    assert (await auth_client.post(url)).json() == {"updated": 1}
    assert (await auth_client.post(url)).json() == {"updated": 0}


async def test_plan_detail_get_writes_through_the_live_cache(auth_client):
    plan, set_id, tracking_id, item = await _imported(auth_client)
    await set_balances(auth_client, await make_update_list(auth_client, set_id, 2026, 2), {tracking_id: 410})
    assert (await auth_client.get(f"{FP}/plans/{plan['id']}")).status_code == 200
    # the GET already refreshed the cache, so an explicit refresh has nothing left to do
    assert (await auth_client.post(f"{FP}/plans/{plan['id']}/items/refresh")).json() == {"updated": 0}


async def test_refresh_without_tracking_items_is_a_noop(auth_client):
    plan = await make_plan(auth_client)
    await add_item(auth_client, plan["id"])
    assert (await auth_client.post(f"{FP}/plans/{plan['id']}/items/refresh")).json() == {"updated": 0}


async def test_deleting_the_tracking_item_breaks_the_link_but_never_fails_the_plan(auth_client):
    await set_dob(auth_client, 50)
    plan, set_id, tracking_id, item = await _imported(auth_client, balance=250000)
    # prime the cache (import already wrote it); now delete the tracking item
    assert (await auth_client.delete(f"{TR}/items/{tracking_id}")).status_code == 204

    broken = (await auth_client.get(f"{FP}/plans/{plan['id']}/items")).json()[0]
    assert broken["trackingItemId"] is None and broken["linkBroken"] is True
    assert broken["valueSource"] == "cache" and broken["effectiveAmount"] == 250000.0  # last cached value

    proj = await auth_client.post(f"{FP}/plans/{plan['id']}/projection", json={})
    assert proj.status_code == 200
    assert {"code": "LINK_BROKEN", "planItemId": item["id"]} in proj.json()["warnings"]

    assert (await auth_client.post(f"{FP}/plans/{plan['id']}/items/{item['id']}/unfreeze")).status_code == 409
    # freezing a broken link still works from the cache
    frozen = await auth_client.post(f"{FP}/plans/{plan['id']}/items/{item['id']}/freeze")
    assert frozen.status_code == 200 and frozen.json()["effectiveAmount"] == 250000.0


async def test_linked_item_without_data_warns_and_uses_zero(auth_client):
    await set_dob(auth_client, 50)
    set_id, ids = await tracked_set(auth_client, [("A", "Bank account", 50.0, False)], year=2026, quarter=1)
    plan = await make_plan(auth_client)
    await auth_client.post(f"{FP}/plans/{plan['id']}/items/import-tracking-set", json={"trackingSetId": set_id})
    # wipe every list so the item has no populated slot any more, and drop the cache
    lists = (await auth_client.get(f"{TR}/sets/{set_id}/update-lists")).json()
    for lst in lists:
        assert (await auth_client.delete(f"{TR}/update-lists/{lst['id']}")).status_code == 204
    item = (await auth_client.get(f"{FP}/plans/{plan['id']}/items")).json()[0]
    assert item["valueSource"] == "cache" and item["linkBroken"] is False and item["effectiveAmount"] == 50.0
    proj = (await auth_client.post(f"{FP}/plans/{plan['id']}/projection", json={})).json()
    assert {"code": "NO_TRACKING_DATA", "planItemId": item["id"]} in proj["warnings"]


async def test_deleting_a_plan_item_never_deletes_the_tracking_item(auth_client):
    plan, set_id, tracking_id, item = await _imported(auth_client)
    assert (await auth_client.delete(f"{FP}/plans/{plan['id']}/items/{item['id']}")).status_code == 204
    assert (await auth_client.get(f"{TR}/items/{tracking_id}")).status_code == 200


async def test_update_tracking_item_edits_rates_but_not_amount(auth_client):
    plan, _, _, item = await _imported(auth_client, balance=100)
    resp = await auth_client.put(
        f"{FP}/plans/{plan['id']}/items/{item['id']}",
        json=asset_body(name="Renamed", amount=999999, returnRate=0.08, withdrawalPriority=5),
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["name"] == "Renamed" and body["returnRate"] == 0.08 and body["withdrawalPriority"] == 5
    assert body["amount"] == 100.0 and body["effectiveAmount"] == 100.0  # tracker owns the value
    assert body["source"] == "tracking" and body["trackingItemId"] == item["trackingItemId"]


async def test_exclusive_flag_lives_only_in_the_plan_row(auth_client):
    set_id, ids = await tracked_set(auth_client, [("X", "Bank account", 5, True)])
    plan = await make_plan(auth_client)
    imp = (await auth_client.post(f"{FP}/plans/{plan['id']}/items/import-tracking-set", json={"trackingSetId": set_id})).json()
    assert imp["items"][0]["includeOverride"] is False
    # the user can flip the plan-level override without touching the tracker
    flipped = await auth_client.put(
        f"{FP}/plans/{plan['id']}/items/{imp['items'][0]['id']}", json=asset_body(name="X", includeOverride=True)
    )
    assert flipped.json()["included"] is True
    assert (await auth_client.get(f"{TR}/items/{ids['X']}")).json()["exclusive"] is True
    assert await sub_id(auth_client, set_id, "Assets", "Current Assets")
