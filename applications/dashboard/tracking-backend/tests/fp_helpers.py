"""Shared API helpers for the financial-plan integration tests."""

from __future__ import annotations

import uuid
from datetime import date

from app.models.item_type import SYSTEM_ITEM_TYPE_IDS
from app.services.financial_plan.common import today_bangkok

FP = "/api/v1/tracking/financial-plan"
TR = "/api/v1/tracking"


def dob_for_age(age: int) -> str:
    today = today_bangkok()
    return date(today.year - age, today.month, min(today.day, 28)).isoformat()


def plan_body(**overrides) -> dict:
    body = {
        "name": f"Plan-{uuid.uuid4().hex[:8]}",
        "retirementAge": 60,
        "lifespanAge": 90,
        "inflationRate": 0.03,
        "defaultReturnRate": 0.05,
        "currentLivingExpenseMonthly": 60000,
        "retirementExpenseMode": "ratio",
        "retirementExpenseRatio": 0.7,
    }
    body.update(overrides)
    return body


def expense_body(**overrides) -> dict:
    body = {
        "name": f"Expense-{uuid.uuid4().hex[:8]}",
        "category": "education",
        "amount": 400000,
        "kind": "recurring",
        "startYear": 2036,
        "endYear": 2039,
        "frequency": "annual",
        "realGrowthRate": 0.02,
    }
    body.update(overrides)
    return body


def stream_body(**overrides) -> dict:
    body = {"name": "Salary", "amountMonthly": 80000, "endMode": "retirement", "realGrowthRate": 0}
    body.update(overrides)
    return body


def asset_body(**overrides) -> dict:
    body = {"kind": "asset", "name": f"Fund-{uuid.uuid4().hex[:6]}", "amount": 1500000, "returnRate": 0.06}
    body.update(overrides)
    return body


def liability_body(**overrides) -> dict:
    body = {
        "kind": "liability",
        "name": f"Loan-{uuid.uuid4().hex[:6]}",
        "amount": 2400000,
        "interestRate": 0.045,
        "monthlyPayment": 18000,
    }
    body.update(overrides)
    return body


async def set_dob(client, age: int = 50) -> str:
    dob = dob_for_age(age)
    resp = await client.put(f"{FP}/profile", json={"dateOfBirth": dob})
    assert resp.status_code == 200, resp.text
    return dob


async def make_plan(client, **overrides) -> dict:
    resp = await client.post(f"{FP}/plans", json=plan_body(**overrides))
    assert resp.status_code == 201, resp.text
    return resp.json()


async def add_item(client, plan_id: str, **overrides) -> dict:
    body = liability_body(**overrides) if overrides.get("kind") == "liability" else asset_body(**overrides)
    resp = await client.post(f"{FP}/plans/{plan_id}/items", json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


async def add_stream(client, plan_id: str, **overrides) -> dict:
    resp = await client.post(f"{FP}/plans/{plan_id}/income-streams", json=stream_body(**overrides))
    assert resp.status_code == 201, resp.text
    return resp.json()


async def add_template(client, **overrides) -> dict:
    resp = await client.post(f"{FP}/expense-templates", json=expense_body(**overrides))
    assert resp.status_code == 201, resp.text
    return resp.json()


async def add_scenario(client, plan_id: str, overrides: dict | None = None, name: str | None = None) -> dict:
    resp = await client.post(
        f"{FP}/plans/{plan_id}/scenarios",
        json={"name": name or f"Scn-{uuid.uuid4().hex[:6]}", "overrides": overrides or {"retirementAge": 58}},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


# ── tracker data (ft_*) ──────────────────────────────────────────────────


async def make_set(client, name: str | None = None) -> str:
    resp = await client.post(f"{TR}/sets", json={"name": name or f"Set-{uuid.uuid4()}"})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def sub_id(client, set_id: str, category: str, sub: str) -> str:
    cats = (await client.get(f"{TR}/sets/{set_id}/categories")).json()
    cat = next(c for c in cats if c["name"] == category)
    subs = (await client.get(f"{TR}/categories/{cat['id']}/sub-categories")).json()
    return next(s for s in subs if s["name"] == sub)["id"]


async def make_item(client, sub: str, name: str, item_type: str = "Bank account", exclusive: bool = False) -> str:
    resp = await client.post(
        f"{TR}/sub-categories/{sub}/items",
        json={"name": name, "typeId": SYSTEM_ITEM_TYPE_IDS[item_type], "exclusive": exclusive},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def make_update_list(client, set_id: str, year: int, quarter: int) -> str:
    resp = await client.post(
        f"{TR}/sets/{set_id}/update-lists",
        json={"transactionDate": f"{year}-{quarter * 3:02d}-15", "quarter": quarter, "year": year},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def set_balances(client, list_id: str, balances: dict[str, float]) -> None:
    resp = await client.put(
        f"{TR}/update-lists/{list_id}/balances",
        json={"balances": [{"trackingItemId": i, "balance": b} for i, b in balances.items()]},
    )
    assert resp.status_code == 200, resp.text


async def tracked_set(client, items: list[tuple[str, str, float, bool]], year: int = 2026, quarter: int = 3):
    """items: (name, type label, balance, exclusive). Returns (set_id, {name: item_id})."""
    set_id = await make_set(client)
    assets_sub = await sub_id(client, set_id, "Assets", "Current Assets")
    ids: dict[str, str] = {}
    for name, type_label, _, exclusive in items:
        ids[name] = await make_item(client, assets_sub, name, type_label, exclusive)
    lst = await make_update_list(client, set_id, year, quarter)
    await set_balances(client, lst, {ids[n]: bal for n, _, bal, _ in items if bal is not None})
    return set_id, ids
