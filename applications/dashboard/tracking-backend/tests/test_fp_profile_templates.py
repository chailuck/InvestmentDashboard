"""Personal facts (DOB) and the future-expense library."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.core.config import get_settings
from app.services.financial_plan.common import today_bangkok

from .fp_helpers import FP, add_template, dob_for_age, expense_body


# ── profile ───────────────────────────────────────────────────────────────


async def test_profile_defaults_to_null_and_upserts(auth_client):
    resp = await auth_client.get(f"{FP}/profile")
    assert resp.status_code == 200 and resp.json() == {"dateOfBirth": None, "currentAge": None}

    dob = dob_for_age(41)
    put = await auth_client.put(f"{FP}/profile", json={"dateOfBirth": dob})
    assert put.status_code == 200 and put.json() == {"dateOfBirth": dob, "currentAge": 41}
    assert (await auth_client.get(f"{FP}/profile")).json() == {"dateOfBirth": dob, "currentAge": 41}

    # idempotent upsert, and it can be cleared
    assert (await auth_client.put(f"{FP}/profile", json={"dateOfBirth": dob})).status_code == 200
    cleared = await auth_client.put(f"{FP}/profile", json={"dateOfBirth": None})
    assert cleared.json() == {"dateOfBirth": None, "currentAge": None}


@pytest.mark.parametrize(
    ("dob", "code"),
    [
        ((today_bangkok() + timedelta(days=1)).isoformat(), "DOB_IN_FUTURE"),
        ("1899-12-31", "DOB_INVALID"),
        ("1900-01-01", "DOB_INVALID"),  # age > 110
    ],
)
async def test_profile_rejects_invalid_dates(auth_client, dob, code):
    resp = await auth_client.put(f"{FP}/profile", json={"dateOfBirth": dob})
    assert resp.status_code == 422
    assert resp.json()["detail"]["code"] == code


async def test_profile_is_per_user_and_validates_shape(auth_client, auth_client_b):
    await auth_client.put(f"{FP}/profile", json={"dateOfBirth": dob_for_age(30)})
    assert (await auth_client_b.get(f"{FP}/profile")).json()["dateOfBirth"] is None
    assert (await auth_client.put(f"{FP}/profile", json={"dateOfBirth": "not-a-date"})).status_code == 422
    assert (await auth_client.put(f"{FP}/profile", json={"dateOfBirth": None, "extra": 1})).status_code == 422


async def test_profile_requires_auth(client):
    assert (await client.get(f"{FP}/profile")).status_code == 401


# ── expense library ───────────────────────────────────────────────────────


async def test_template_crud_roundtrip_and_camel_case_shape(auth_client):
    created = await add_template(auth_client, name="Child university", note="n")
    assert {"id", "name", "category", "amount", "kind", "startYear", "endYear", "frequency",
            "intervalYears", "realGrowthRate", "note", "createdAt", "updatedAt"} <= created.keys()
    assert created["amount"] == 400000.0 and created["intervalYears"] is None

    got = await auth_client.get(f"{FP}/expense-templates/{created['id']}")
    assert got.status_code == 200 and got.json()["name"] == "Child university"

    body = expense_body(name="Child university", amount=500000, endYear=2040)
    upd = await auth_client.put(f"{FP}/expense-templates/{created['id']}", json=body)
    assert upd.status_code == 200 and upd.json()["amount"] == 500000.0 and upd.json()["endYear"] == 2040

    assert (await auth_client.delete(f"{FP}/expense-templates/{created['id']}")).status_code == 204
    assert (await auth_client.get(f"{FP}/expense-templates/{created['id']}")).status_code == 404


async def test_template_list_pagination_search_and_user_scoping(auth_client, auth_client_b):
    for name in ("Alpha 100%", "Alpha two", "Beta"):
        await add_template(auth_client, name=name)
    await add_template(auth_client_b, name="Alpha of B")

    page = (await auth_client.get(f"{FP}/expense-templates?limit=2&offset=0")).json()
    assert page["total"] == 3 and page["limit"] == 2 and len(page["items"]) == 2
    rest = (await auth_client.get(f"{FP}/expense-templates?limit=2&offset=2")).json()
    assert len(rest["items"]) == 1

    found = (await auth_client.get(f"{FP}/expense-templates?q=alpha")).json()
    assert [i["name"] for i in found["items"]] == ["Alpha 100%", "Alpha two"]
    literal = (await auth_client.get(f"{FP}/expense-templates?q=100%25")).json()  # '%' is not a wildcard
    assert [i["name"] for i in literal["items"]] == ["Alpha 100%"]

    assert (await auth_client.get(f"{FP}/expense-templates?limit=0")).status_code == 422
    assert (await auth_client.get(f"{FP}/expense-templates?limit=201")).status_code == 422
    assert (await auth_client.get(f"{FP}/expense-templates?offset=-1")).status_code == 422


async def test_template_duplicate_name_and_cap_conflict(auth_client, monkeypatch):
    await add_template(auth_client, name="Dup")
    resp = await auth_client.post(f"{FP}/expense-templates", json=expense_body(name="Dup"))
    assert resp.status_code == 409 and "already exists" in resp.json()["detail"]

    other = await add_template(auth_client, name="Other")
    clash = await auth_client.put(f"{FP}/expense-templates/{other['id']}", json=expense_body(name="Dup"))
    assert clash.status_code == 409

    monkeypatch.setattr(get_settings(), "fp_max_templates", 2)
    over = await auth_client.post(f"{FP}/expense-templates", json=expense_body(name="Third"))
    assert over.status_code == 409 and "limit" in over.json()["detail"]


@pytest.mark.parametrize(
    "changes",
    [
        {"name": ""},
        {"name": "x" * 256},
        {"amount": -1},
        {"amount": 10**13},
        {"category": "luxury"},
        {"kind": "weekly"},
        {"startYear": 1899},
        {"startYear": 2201},
        {"kind": "recurring", "endYear": 2030, "startYear": 2035, "frequency": "annual"},  # end < start
        {"kind": "recurring", "endYear": None, "frequency": "annual"},  # recurring needs endYear
        {"kind": "recurring", "frequency": None},  # recurring needs frequency
        {"kind": "recurring", "frequency": "every_n_years", "intervalYears": None},
        {"kind": "recurring", "frequency": "every_n_years", "intervalYears": 1},
        {"kind": "recurring", "frequency": "annual", "intervalYears": 3},
        {"kind": "one_time", "endYear": 2040, "frequency": None},
        {"kind": "one_time", "endYear": None, "frequency": "annual"},
        {"realGrowthRate": 0.6},
        {"note": "n" * 2001},
        {"unknownField": 1},
    ],
)
async def test_template_validation_422(auth_client, changes):
    resp = await auth_client.post(f"{FP}/expense-templates", json=expense_body(**changes))
    assert resp.status_code == 422, resp.text


async def test_template_one_time_and_every_n_years_are_accepted(auth_client):
    one = await auth_client.post(
        f"{FP}/expense-templates",
        json=expense_body(name="Car", kind="one_time", endYear=None, frequency=None, startYear=2030),
    )
    assert one.status_code == 201 and one.json()["frequency"] is None
    nth = await auth_client.post(
        f"{FP}/expense-templates",
        json=expense_body(name="Roof", frequency="every_n_years", intervalYears=5, endYear=2060),
    )
    assert nth.status_code == 201 and nth.json()["intervalYears"] == 5
