"""Authorization matrix: every financial-plan route x {no token -> 401,
other user -> 404}. Foreign ids embedded in bodies are 404 too, and a
rejected call leaves no trace."""

from __future__ import annotations

import uuid

import pytest

from main import fastapi_app

from .conftest import make_token
from .fp_helpers import (
    FP,
    add_scenario,
    add_stream,
    add_template,
    asset_body,
    expense_body,
    make_plan,
    plan_body,
    stream_body,
    tracked_set,
)

PREFIX_LEN = len(FP)


def _registered_routes() -> set[tuple[str, str]]:
    routes = set()
    for route in fastapi_app.routes:
        path = getattr(route, "path", "")
        if path.startswith(FP + "/"):
            for method in route.methods - {"HEAD", "OPTIONS"}:
                routes.add((method, path[PREFIX_LEN:]))
    return routes


# (method, template, body-factory(ids) -> json or None)
MATRIX: list[tuple[str, str, object]] = [
    ("GET", "/profile", None),
    ("PUT", "/profile", {"dateOfBirth": None}),
    ("GET", "/expense-templates", None),
    ("POST", "/expense-templates", lambda ids: expense_body()),
    ("GET", "/expense-templates/{template_id}", None),
    ("PUT", "/expense-templates/{template_id}", lambda ids: expense_body()),
    ("DELETE", "/expense-templates/{template_id}", None),
    ("GET", "/plans", None),
    ("POST", "/plans", lambda ids: plan_body()),
    ("GET", "/plans/{plan_id}", None),
    ("PUT", "/plans/{plan_id}", lambda ids: {**plan_body(), "rowVersion": 1}),
    ("DELETE", "/plans/{plan_id}", None),
    ("POST", "/plans/{plan_id}/copy", {}),
    ("GET", "/plans/{plan_id}/type-rules", None),
    ("PUT", "/plans/{plan_id}/type-rules", {"rules": []}),
    ("GET", "/plans/{plan_id}/items", None),
    ("POST", "/plans/{plan_id}/items", lambda ids: asset_body()),
    ("POST", "/plans/{plan_id}/items/import-tracking-set", lambda ids: {"trackingSetId": ids["set_id"]}),
    ("POST", "/plans/{plan_id}/items/refresh", None),
    ("PUT", "/plans/{plan_id}/items/{item_id}", lambda ids: asset_body()),
    ("DELETE", "/plans/{plan_id}/items/{item_id}", None),
    ("POST", "/plans/{plan_id}/items/{item_id}/freeze", None),
    ("POST", "/plans/{plan_id}/items/{item_id}/unfreeze", None),
    ("GET", "/plans/{plan_id}/income-streams", None),
    ("POST", "/plans/{plan_id}/income-streams", lambda ids: stream_body()),
    ("PUT", "/plans/{plan_id}/income-streams/{stream_id}", lambda ids: stream_body()),
    ("DELETE", "/plans/{plan_id}/income-streams/{stream_id}", None),
    ("GET", "/plans/{plan_id}/expenses", None),
    ("POST", "/plans/{plan_id}/expenses", lambda ids: expense_body()),
    ("POST", "/plans/{plan_id}/expenses/from-template", lambda ids: {"templateId": ids["template_id"]}),
    ("POST", "/plans/{plan_id}/expenses/copy-from-plan", lambda ids: {"sourcePlanId": ids["plan_id"]}),
    ("PUT", "/plans/{plan_id}/expenses/{expense_id}", lambda ids: expense_body()),
    ("DELETE", "/plans/{plan_id}/expenses/{expense_id}", None),
    ("POST", "/plans/{plan_id}/expenses/{expense_id}/resync", {"confirm": True}),
    ("POST", "/plans/{plan_id}/projection", {}),
    ("POST", "/plans/{plan_id}/compare", {}),
    ("GET", "/plans/{plan_id}/scenarios", None),
    ("POST", "/plans/{plan_id}/scenarios", lambda ids: {"name": "x", "overrides": {}}),
    ("GET", "/plans/{plan_id}/scenarios/{scenario_id}", None),
    ("PUT", "/plans/{plan_id}/scenarios/{scenario_id}", lambda ids: {"name": "x", "overrides": {}}),
    ("DELETE", "/plans/{plan_id}/scenarios/{scenario_id}", None),
    ("POST", "/plans/{plan_id}/solve", {"lever": "retirement_age"}),
]

# routes that act on the CALLER's own collection and have no foreign resource id
OWN_SCOPE = {
    ("GET", "/profile"),
    ("PUT", "/profile"),
    ("GET", "/expense-templates"),
    ("POST", "/expense-templates"),
    ("GET", "/plans"),
    ("POST", "/plans"),
}


def test_matrix_covers_every_registered_route():
    assert {(m, t) for m, t, _ in MATRIX} == _registered_routes()


async def _owner_resources(client) -> dict[str, str]:
    plan = await make_plan(client, name="Owned")
    set_id, tracked = await tracked_set(client, [("Bank", "Bank account", 1000, False)])
    imported = (
        await client.post(f"{FP}/plans/{plan['id']}/items/import-tracking-set", json={"trackingSetId": set_id})
    ).json()["items"][0]
    template = await add_template(client)
    expense = (await client.post(f"{FP}/plans/{plan['id']}/expenses", json=expense_body())).json()
    return {
        "plan_id": plan["id"],
        "item_id": imported["id"],
        "stream_id": (await add_stream(client, plan["id"]))["id"],
        "expense_id": expense["id"],
        "scenario_id": (await add_scenario(client, plan["id"]))["id"],
        "template_id": template["id"],
        "set_id": set_id,
        "tracking_item_id": tracked["Bank"],
    }


async def _snapshot(client, ids: dict[str, str]) -> dict:
    pid = ids["plan_id"]
    out = {}
    for name, path in {
        "plan": f"/plans/{pid}",
        "items": f"/plans/{pid}/items",
        "streams": f"/plans/{pid}/income-streams",
        "expenses": f"/plans/{pid}/expenses",
        "scenarios": f"/plans/{pid}/scenarios",
        "templates": "/expense-templates",
        "rules": f"/plans/{pid}/type-rules",
    }.items():
        resp = await client.get(f"{FP}{path}")
        assert resp.status_code == 200, (path, resp.text)
        out[name] = resp.json()
    return out


@pytest.mark.parametrize(
    ("method", "template", "body"),
    [row for row in MATRIX if (row[0], row[1]) not in OWN_SCOPE],
    ids=lambda v: v if isinstance(v, str) else "",
)
async def test_other_user_gets_404_and_nothing_changes(auth_client, auth_client_b, method, template, body):
    ids = await _owner_resources(auth_client)
    before = await _snapshot(auth_client, ids)

    payload = body(ids) if callable(body) else body
    path = FP + template.format(**ids)
    resp = await auth_client_b.request(method, path, json=payload)
    assert resp.status_code == 404, (method, path, resp.status_code, resp.text)
    assert "detail" in resp.json()

    assert await _snapshot(auth_client, ids) == before  # no side effects on the owner
    assert (await auth_client_b.get(f"{FP}/plans")).json()["total"] == 0  # and none on the caller


@pytest.mark.parametrize(("method", "template", "body"), MATRIX, ids=lambda v: v if isinstance(v, str) else "")
async def test_unauthenticated_gets_401(client, method, template, body):
    placeholder = str(uuid.uuid4())
    path = FP + template.format(**{k: placeholder for k in ("plan_id", "item_id", "stream_id", "expense_id", "scenario_id", "template_id")})
    payload = body({"set_id": placeholder, "template_id": placeholder, "plan_id": placeholder}) if callable(body) else body
    resp = await client.request(method, path, json=payload)
    assert resp.status_code == 401, (method, path, resp.status_code)


async def test_invalid_expired_and_revoked_tokens_are_rejected(client, fake_redis, user_a_id):
    url = f"{FP}/profile"
    assert (await client.get(url, headers={"Authorization": "Bearer garbage"})).status_code == 401
    expired, _ = make_token(user_a_id, expired=True)
    assert (await client.get(url, headers={"Authorization": f"Bearer {expired}"})).status_code == 401
    good, jti = make_token(user_a_id)
    fake_redis.exists.return_value = 1  # jti is blacklisted
    assert (await client.get(url, headers={"Authorization": f"Bearer {good}"})).status_code == 401


# ── body-embedded foreign ids ──────────────────────────────────────────────


async def test_foreign_ids_inside_request_bodies_are_404(auth_client, auth_client_b):
    ids = await _owner_resources(auth_client)
    mine = await make_plan(auth_client_b, name="B-plan")
    base = f"{FP}/plans/{mine['id']}"
    foreign_item = ids["item_id"]

    cases = [
        ("POST", f"{base}/expenses/from-template", {"templateId": ids["template_id"]}),
        ("POST", f"{base}/expenses/copy-from-plan", {"sourcePlanId": ids["plan_id"]}),
        ("POST", f"{base}/items/import-tracking-set", {"trackingSetId": ids["set_id"]}),
        ("POST", f"{base}/compare", {"scenarioIds": [ids["scenario_id"]]}),
        ("POST", f"{base}/projection", {"scenarioId": ids["scenario_id"]}),
        ("POST", f"{base}/solve", {"lever": "retirement_age", "baseScenarioId": ids["scenario_id"]}),
        ("POST", f"{base}/items", asset_body(itemTypeId=str(uuid.uuid4()))),
        (
            "POST",
            f"{base}/scenarios",
            {"name": "leak", "overrides": {"investmentReturn": {"itemReturns": [{"planItemId": foreign_item, "returnRate": 0.1}]}}},
        ),
        (
            "POST",
            f"{base}/projection",
            {"overrides": {"cashFlow": {"extraMonthlyDebtPayment": [{"planItemId": foreign_item, "amount": 1}]}}},
        ),
    ]
    for method, path, body in cases:
        resp = await auth_client_b.request(method, path, json=body)
        assert resp.status_code == 404, (path, resp.status_code, resp.text)

    # identical to a nonexistent id (existence is never revealed)
    ghost = await auth_client_b.post(f"{base}/expenses/from-template", json={"templateId": str(uuid.uuid4())})
    real = await auth_client_b.post(f"{base}/expenses/from-template", json={"templateId": ids["template_id"]})
    assert ghost.status_code == real.status_code == 404 and ghost.json() == real.json()

    assert (await auth_client_b.get(f"{base}/expenses")).json() == []
    assert (await auth_client_b.get(f"{base}/items")).json() == []
    assert (await auth_client_b.get(f"{base}/scenarios")).json() == []


async def test_user_b_cannot_see_user_a_in_lists(auth_client, auth_client_b):
    await _owner_resources(auth_client)
    assert (await auth_client_b.get(f"{FP}/plans")).json()["items"] == []
    assert (await auth_client_b.get(f"{FP}/expense-templates")).json()["items"] == []


async def test_tracking_data_of_another_user_is_never_read(auth_client, auth_client_b):
    """User B points a manual-turned-tracking row at A's data: import of A's
    set is refused and A's balances never surface in B's plan."""
    ids = await _owner_resources(auth_client)
    mine = await make_plan(auth_client_b, name="B")
    resp = await auth_client_b.post(
        f"{FP}/plans/{mine['id']}/items/import-tracking-set", json={"trackingSetId": ids["set_id"]}
    )
    assert resp.status_code == 404
    assert (await auth_client_b.get(f"{FP}/plans/{mine['id']}/items")).json() == []
