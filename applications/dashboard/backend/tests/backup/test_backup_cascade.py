"""C1 regression: per-table ``mode=replace`` must not silently cascade-wipe
dependent tables (notably other users' ``fp_*`` financial-plan data)."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from app.api.v1.endpoints.backup import _owner_service
from app.services.backup import fk_dependents
from tests.backup.test_backup_api import API, SET_ID, UID, _count, _seed_full

pytestmark = pytest.mark.asyncio

PLAN_ID = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
SCN_ID = "cccccccc-cccc-cccc-cccc-cccccccccccc"


async def _seed_fp(sm) -> None:
    async with sm() as s:
        await s.execute(
            text(
                "INSERT INTO fp_plan (id, user_id, name, retirement_age, lifespan_age, tracking_set_id) "
                "VALUES (:id, :u, 'Plan', 60, 90, :s)"
            ),
            {"id": PLAN_ID, "u": UID, "s": SET_ID},
        )
        await s.execute(
            text(
                "INSERT INTO fp_scenario (id, user_id, plan_id, name, overrides) "
                "VALUES (:id, :u, :p, 'Base', CAST(:o AS jsonb))"
            ),
            {"id": SCN_ID, "u": UID, "p": PLAN_ID, "o": '{"inflation_rate": 0.04, "k": [1, 2]}'},
        )
        await s.execute(
            text("INSERT INTO fp_user_profile (user_id, date_of_birth) VALUES (:u, '1980-02-29')"),
            {"u": UID},
        )
        await s.commit()


def _files(set_id: str | None = None):
    sid = set_id or str(uuid.uuid4())
    return {"file": ("s.psv", f"id|user_id|name\n{sid}|{UID}|New Set\n".encode(), "text/plain")}


@pytest.mark.parametrize(
    "target,edges,expected",
    [
        ("a", [], []),
        ("a", [("b", "a")], ["b"]),
        ("a", [("b", "a"), ("c", "b"), ("d", "x")], ["b", "c"]),
        ("a", [("a", "a"), ("b", "a"), ("a", "b")], ["b"]),  # self-ref / cycle excludes target
        ("b", [("b", "a")], []),  # parents are not dependents
    ],
)
def test_fk_dependents_pure(target, edges, expected):
    assert fk_dependents(target, edges) == expected


def test_owner_service_labels_fp_as_tracking_backend():
    assert _owner_service("fp_plan") == "tracking-backend"
    assert _owner_service("ft_category") == "tracking-backend"
    assert _owner_service("users") == "backend"


async def test_replace_without_ack_returns_409_and_deletes_nothing(admin_bk_client, bk_sessionmaker):
    await _seed_full(bk_sessionmaker)
    await _seed_fp(bk_sessionmaker)
    r = await admin_bk_client.post(
        f"{API}/import-table/ft_tracking_set",
        files=_files(),
        params={"mode": "replace", "confirm": "REPLACE ft_tracking_set"},
    )
    assert r.status_code == 409, r.text
    body = r.json()
    assert body["type"] == "urn:backup:error:cascade-ack-required"
    assert "fp_plan" in body["dependent_tables"] and "fp_scenario" in body["dependent_tables"]
    assert "ft_category" in body["dependent_tables"]
    assert "acknowledge_cascade" in body["detail"]
    assert await _count(bk_sessionmaker, "ft_tracking_set") == 1
    assert await _count(bk_sessionmaker, "fp_plan") == 1
    assert await _count(bk_sessionmaker, "fp_scenario") == 1


async def test_replace_with_ack_proceeds_and_cascades(admin_bk_client, bk_sessionmaker):
    await _seed_full(bk_sessionmaker)
    await _seed_fp(bk_sessionmaker)
    r = await admin_bk_client.post(
        f"{API}/import-table/ft_tracking_set",
        files=_files(),
        params={"mode": "replace", "confirm": "REPLACE ft_tracking_set", "acknowledge_cascade": "true"},
    )
    assert r.status_code == 200, r.text
    assert await _count(bk_sessionmaker, "ft_tracking_set") == 1
    assert await _count(bk_sessionmaker, "fp_plan") == 0  # documented consequence of the ack


async def test_bad_confirm_still_400_before_cascade_check(admin_bk_client, bk_sessionmaker):
    await _seed_full(bk_sessionmaker)
    r = await admin_bk_client.post(
        f"{API}/import-table/ft_tracking_set", files=_files(), params={"mode": "replace"}
    )
    assert r.status_code == 400
    assert r.json()["type"] == "urn:backup:error:confirm-required"


async def test_leaf_table_replace_needs_no_ack(admin_bk_client, bk_sessionmaker):
    await _seed_full(bk_sessionmaker)
    await _seed_fp(bk_sessionmaker)
    psv = f"id|user_id|plan_id|name\n{uuid.uuid4()}|{UID}|{PLAN_ID}|Only\n".encode()
    r = await admin_bk_client.post(
        f"{API}/import-table/fp_scenario",
        files={"file": ("s.psv", psv, "text/plain")},
        params={"mode": "replace", "confirm": "REPLACE fp_scenario"},
    )
    assert r.status_code == 200, r.text
    assert await _count(bk_sessionmaker, "fp_scenario") == 1
    assert await _count(bk_sessionmaker, "fp_plan") == 1


async def test_append_never_requires_ack(admin_bk_client, bk_sessionmaker):
    await _seed_full(bk_sessionmaker)
    r = await admin_bk_client.post(
        f"{API}/import-table/ft_tracking_set", files=_files(), params={"mode": "append"}
    )
    assert r.status_code == 200, r.text


async def test_fp_jsonb_date_full_backup_round_trip(admin_bk_client, bk_sessionmaker, bk_backup_dir):
    await _seed_full(bk_sessionmaker)
    await _seed_fp(bk_sessionmaker)
    meta = (await admin_bk_client.post(f"{API}/create")).json()
    async with bk_sessionmaker() as s:
        await s.execute(text("TRUNCATE TABLE fp_user_profile, fp_scenario, fp_plan"))
        await s.commit()
    r = await admin_bk_client.post(
        f"{API}/restore/{meta['filename']}",
        json={"mode": "replace_all", "confirm": "REPLACE ALL DATA"},
    )
    assert r.status_code == 200, r.text  # replace_all path unaffected by cascade guard
    async with bk_sessionmaker() as s:
        ov = (await s.execute(text("SELECT overrides FROM fp_scenario"))).scalar_one()
        dob = (await s.execute(text("SELECT date_of_birth::text FROM fp_user_profile"))).scalar_one()
        tsid = (await s.execute(text("SELECT tracking_set_id::text FROM fp_plan"))).scalar_one()
    assert ov == {"inflation_rate": 0.04, "k": [1, 2]}
    assert dob == "1980-02-29"
    assert tsid == SET_ID


async def test_fp_psv_jsonb_date_round_trip(admin_bk_client, bk_sessionmaker):
    await _seed_full(bk_sessionmaker)
    await _seed_fp(bk_sessionmaker)
    exp = await admin_bk_client.get(f"{API}/export-table/fp_scenario")
    assert exp.status_code == 200
    async with bk_sessionmaker() as s:
        await s.execute(text("TRUNCATE TABLE fp_scenario"))
        await s.commit()
    r = await admin_bk_client.post(
        f"{API}/import-table/fp_scenario",
        files={"file": ("s.psv", exp.text.encode(), "text/plain")},
        params={"mode": "append"},
    )
    assert r.status_code == 200, r.text
    async with bk_sessionmaker() as s:
        ov = (await s.execute(text("SELECT overrides FROM fp_scenario"))).scalar_one()
    assert ov == {"inflation_rate": 0.04, "k": [1, 2]}
