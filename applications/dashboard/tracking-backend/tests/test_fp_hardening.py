"""Gate-4 remediation: F3 (non-finite JSON -> 422, not 500) and F5 (quota
check-then-insert must be race-free via the parent plan row lock)."""

from __future__ import annotations

import asyncio
import math

import pytest

from app.core.config import get_settings
from app.core.validation import sanitize_non_finite

from .fp_helpers import FP, TR, asset_body, expense_body, make_plan, stream_body

JSON = {"Content-Type": "application/json"}


# ── F3 ────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "value,expected",
    [
        (float("nan"), "NaN"),
        (float("inf"), "Infinity"),
        (float("-inf"), "-Infinity"),
        (1.5, 1.5),
        ("x", "x"),
        (None, None),
        ({"a": [float("nan"), {"b": float("inf")}], "c": 1}, {"a": ["NaN", {"b": "Infinity"}], "c": 1}),
        ((float("-inf"), 2), ["-Infinity", 2]),
    ],
)
def test_sanitize_non_finite(value, expected):
    assert sanitize_non_finite(value) == expected


@pytest.mark.parametrize("literal", ["NaN", "Infinity", "-Infinity"])
async def test_fp_endpoint_non_finite_json_is_422_not_500(auth_client, literal):
    body = (
        '{"kind":"asset","name":"x","amount":%s,"returnRate":0.05}' % literal
    ).encode()
    plan = await make_plan(auth_client)
    resp = await auth_client.post(f"{FP}/plans/{plan['id']}/items", content=body, headers=JSON)
    assert resp.status_code == 422, resp.text
    detail = resp.json()["detail"]
    assert isinstance(detail, list) and detail
    assert any(e.get("input") == literal for e in detail)


async def test_non_finite_json_on_other_tracking_endpoint_is_422(auth_client):
    resp = await auth_client.post(
        f"{TR}/sets", content=b'{"name": NaN}', headers=JSON
    )
    assert resp.status_code == 422, resp.text


async def test_ordinary_validation_error_shape_unchanged(auth_client):
    plan = await make_plan(auth_client)
    resp = await auth_client.post(f"{FP}/plans/{plan['id']}/items", json={"kind": "asset"})
    assert resp.status_code == 422
    errs = resp.json()["detail"]
    assert all({"type", "loc", "msg"} <= set(e) for e in errs)
    assert not any(isinstance(e.get("input"), float) and math.isnan(e["input"]) for e in errs)


# ── F5 ────────────────────────────────────────────────────────────────────


def _summary(codes: list[int]) -> tuple[int, int]:
    return codes.count(201), codes.count(409)


async def test_concurrent_item_creates_cannot_exceed_cap(auth_client, monkeypatch):
    plan = await make_plan(auth_client)
    monkeypatch.setattr(get_settings(), "fp_max_items_per_plan", 2)
    rs = await asyncio.gather(
        *[auth_client.post(f"{FP}/plans/{plan['id']}/items", json=asset_body()) for _ in range(8)]
    )
    assert _summary([r.status_code for r in rs]) == (2, 6)
    assert len((await auth_client.get(f"{FP}/plans/{plan['id']}/items")).json()) == 2


async def test_concurrent_expense_creates_cannot_exceed_cap(auth_client, monkeypatch):
    plan = await make_plan(auth_client)
    monkeypatch.setattr(get_settings(), "fp_max_expenses_per_plan", 2)
    rs = await asyncio.gather(
        *[
            auth_client.post(f"{FP}/plans/{plan['id']}/expenses", json=expense_body(name=f"E{i}"))
            for i in range(8)
        ]
    )
    assert _summary([r.status_code for r in rs]) == (2, 6)


async def test_concurrent_stream_creates_cannot_exceed_cap(auth_client, monkeypatch):
    plan = await make_plan(auth_client)
    monkeypatch.setattr(get_settings(), "fp_max_streams_per_plan", 2)
    rs = await asyncio.gather(
        *[
            auth_client.post(f"{FP}/plans/{plan['id']}/income-streams", json=stream_body(name=f"S{i}"))
            for i in range(8)
        ]
    )
    assert _summary([r.status_code for r in rs]) == (2, 6)


async def test_concurrent_scenario_creates_cannot_exceed_cap(auth_client, monkeypatch):
    plan = await make_plan(auth_client)
    monkeypatch.setattr(get_settings(), "fp_max_scenarios_per_plan", 2)
    rs = await asyncio.gather(
        *[
            auth_client.post(
                f"{FP}/plans/{plan['id']}/scenarios",
                json={"name": f"Scn{i}", "overrides": {"retirementAge": 58}},
            )
            for i in range(8)
        ]
    )
    assert _summary([r.status_code for r in rs]) == (2, 6)
