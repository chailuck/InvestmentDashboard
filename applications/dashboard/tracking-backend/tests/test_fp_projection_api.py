"""Projection, scenarios, compare and solve over HTTP (contract + behaviour)."""

from __future__ import annotations

import uuid

import pytest
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.services.financial_plan.common import today_bangkok

from .fp_helpers import (
    FP,
    add_item,
    add_scenario,
    add_stream,
    liability_body,
    make_plan,
)

AS_OF = "2026-01-01"


async def _dob(client, iso: str = "1966-01-01"):
    resp = await client.put(f"{FP}/profile", json={"dateOfBirth": iso})
    assert resp.status_code == 200, resp.text


async def _golden_plan(client) -> dict:
    """age 60 on 2026-01-01, R=60, lifespan 62, 0% inflation/returns, target
    10,000/month, one 1,000,000 asset (= engine golden G1 shifted to age 60)."""
    await _dob(client)
    plan = await make_plan(
        client,
        retirementAge=60,
        lifespanAge=62,
        inflationRate=0,
        defaultReturnRate=0,
        currentLivingExpenseMonthly=0,
        retirementExpenseMode="amount",
        retirementExpenseAmountMonthly=10000,
    )
    await add_item(client, plan["id"], name="Fund", amount=1000000, returnRate=0)
    return plan


async def _needy_plan(client) -> dict:
    """age 40 on 2026-01-01; shortfall that every solver lever can close."""
    await _dob(client, "1986-01-01")
    plan = await make_plan(
        client,
        retirementAge=60,
        lifespanAge=85,
        inflationRate=0.02,
        defaultReturnRate=0.04,
        currentLivingExpenseMonthly=30000,
        retirementExpenseMode="amount",
        retirementExpenseAmountMonthly=70000,
    )
    await add_stream(client, plan["id"], name="Salary", amountMonthly=60000)
    await add_item(client, plan["id"], name="Fund", amount=2000000, returnRate=0.04)
    return plan


def _project(client, plan_id, body=None, query=""):
    return client.post(f"{FP}/plans/{plan_id}/projection{query}", json={"asOfDate": AS_OF, **(body or {})})


# ── projection ─────────────────────────────────────────────────────────────


async def test_projection_matches_golden_numbers_and_contract_shape(auth_client):
    plan = await _golden_plan(auth_client)
    resp = await _project(auth_client, plan["id"])
    assert resp.status_code == 200, resp.text
    body = resp.json()

    assert body["planId"] == plan["id"] and body["scenarioId"] is None and body["asOfDate"] == AS_OF
    assert (body["currentAge"], body["retirementAge"], body["lifespanAge"]) == (60, 60, 62)
    assert body["inflationRate"] == 0.0

    s = body["summary"]
    assert s["meetsTarget"] is True and s["depletionAge"] is None
    assert s["effectiveTargetMonthlyIncomeToday"] == 10000.0
    assert s["requiredCapital"] == {"nominal": 240000.0, "real": 240000.0}
    assert s["projectedAtRetirement"] == {"nominal": 1000000.0, "real": 1000000.0}
    assert s["endingBalance"] == {"nominal": 760000.0, "real": 760000.0}
    assert s["fundedRatio"] == pytest.approx(4.166667) and s["netWorthNow"] == 1000000.0
    assert s["shortfall"] == {"nominal": 0.0, "real": 0.0} and s["surplus"]["nominal"] == 760000.0
    assert s["unmetNeedTotal"] == {"nominal": 0.0, "real": 0.0} and s["blendedReturnRate"] == 0.0

    assert [y["age"] for y in body["years"]] == [60, 61] and [y["year"] for y in body["years"]] == [2026, 2027]
    y0 = body["years"][0]
    assert {"year", "age", "phase", "incomeNominal", "livingExpenseNominal", "futureExpenseNominal",
            "liabilityPaymentNominal", "netCashFlowNominal", "withdrawalNominal", "unmetNeedNominal",
            "assetsEndNominal", "liabilitiesEndNominal", "netWorthEndNominal", "deflator",
            "assetsEndReal", "netWorthEndReal"} == set(y0)  # byItem omitted by default
    assert y0["phase"] == "retirement" and y0["withdrawalNominal"] == 120000.0 and y0["assetsEndNominal"] == 880000.0
    assert isinstance(y0["deflator"], float) and y0["deflator"] == 1.0

    assert body["warnings"] == []
    assert body["inputsEcho"] == {
        "includedItems": 1,
        "excludedItems": 0,
        "asOfByItem": [{"planItemId": body["inputsEcho"]["asOfByItem"][0]["planItemId"], "asOf": None, "valueSource": "manual"}],
    }


async def test_projection_detail_items_adds_per_item_series(auth_client):
    plan = await _golden_plan(auth_client)
    item_id = (await auth_client.get(f"{FP}/plans/{plan['id']}/items")).json()[0]["id"]
    body = (await _project(auth_client, plan["id"], query="?detail=items")).json()
    first = body["years"][0]
    assert first["byItem"] == [{"planItemId": item_id, "endNominal": 880000.0}]
    assert first["savingsPoolEndNominal"] == 0.0
    assert (await _project(auth_client, plan["id"], query="?detail=bogus")).status_code == 422


async def test_projection_body_is_optional_and_defaults_the_as_of_date(auth_client):
    await _dob(auth_client, "1980-06-15")
    plan = await make_plan(auth_client)
    resp = await auth_client.post(f"{FP}/plans/{plan['id']}/projection")
    assert resp.status_code == 200
    assert resp.json()["asOfDate"] == today_bangkok().isoformat()
    assert "NO_ASSETS" in [w["code"] for w in resp.json()["warnings"]]


async def test_projection_precondition_errors_are_structured_422(auth_client):
    plan = await make_plan(auth_client)
    missing = await auth_client.post(f"{FP}/plans/{plan['id']}/projection", json={})
    assert missing.status_code == 422
    assert missing.json()["detail"]["code"] == "DOB_REQUIRED" and missing.json()["detail"]["message"]

    await _dob(auth_client, "2000-01-01")
    before_birth = await auth_client.post(f"{FP}/plans/{plan['id']}/projection", json={"asOfDate": "1999-01-01"})
    assert before_birth.json()["detail"]["code"] == "DOB_IN_FUTURE"

    old = await auth_client.post(f"{FP}/plans/{plan['id']}/projection", json={"asOfDate": "2095-01-01"})
    assert old.status_code == 422 and old.json()["detail"]["code"] == "HORIZON_INVALID"

    # a body that is not valid JSON object fields -> FastAPI 422 list
    assert (await auth_client.post(f"{FP}/plans/{plan['id']}/projection", json={"asOfDate": "garbage"})).status_code == 422
    assert (await auth_client.post(f"{FP}/plans/{plan['id']}/projection", json={"unknown": 1})).status_code == 422


async def test_projection_applies_inline_overrides_without_persisting(auth_client):
    plan = await _golden_plan(auth_client)
    before = (await auth_client.get(f"{FP}/plans/{plan['id']}")).json()
    resp = await _project(auth_client, plan["id"], {"overrides": {"retirementAge": 61, "retirementIncome": {"targetMonthlyIncome": 20000}}})
    body = resp.json()
    assert resp.status_code == 200 and body["retirementAge"] == 61
    assert body["summary"]["effectiveTargetMonthlyIncomeToday"] == 20000.0
    assert body["years"][0]["phase"] == "accumulation" and body["summary"]["meetsTarget"] is True
    assert (await auth_client.get(f"{FP}/plans/{plan['id']}")).json() == before  # nothing stored
    assert (await auth_client.get(f"{FP}/plans/{plan['id']}/scenarios")).json() == []


async def test_projection_rejects_both_overrides_and_scenario_id(auth_client):
    plan = await _golden_plan(auth_client)
    scn = await add_scenario(auth_client, plan["id"])
    resp = await _project(auth_client, plan["id"], {"overrides": {"retirementAge": 61}, "scenarioId": scn["id"]})
    assert resp.status_code == 400


async def test_projection_with_scenario_id_and_unknown_scenario(auth_client):
    plan = await _golden_plan(auth_client)
    scn = await add_scenario(auth_client, plan["id"], {"retirementAge": 61})
    body = (await _project(auth_client, plan["id"], {"scenarioId": scn["id"]})).json()
    assert body["scenarioId"] == scn["id"] and body["retirementAge"] == 61
    assert (await _project(auth_client, plan["id"], {"scenarioId": str(uuid.uuid4())})).status_code == 404


async def test_excluded_items_are_echoed_and_do_not_count(auth_client):
    plan = await _golden_plan(auth_client)
    await add_item(auth_client, plan["id"], name="Hidden", amount=9999999, includeOverride=False)
    body = (await _project(auth_client, plan["id"])).json()
    assert body["inputsEcho"]["includedItems"] == 1 and body["inputsEcho"]["excludedItems"] == 1
    assert body["summary"]["netWorthNow"] == 1000000.0


async def test_future_expenses_streams_and_liabilities_flow_into_the_projection(auth_client):
    await _dob(auth_client, "1976-01-01")  # age 50
    plan = await make_plan(
        auth_client, retirementAge=52, lifespanAge=54, inflationRate=0, defaultReturnRate=0.10,
        currentLivingExpenseMonthly=6000, retirementExpenseMode="amount", retirementExpenseAmountMonthly=5000,
    )
    await add_item(auth_client, plan["id"], name="Fund", amount=100000, returnRate=0.10)
    await add_stream(auth_client, plan["id"], name="Job", amountMonthly=10000)
    await add_item(auth_client, plan["id"], **liability_body(name="Loan", amount=120000, interestRate=0, monthlyPayment=1000))
    exp = await auth_client.post(
        f"{FP}/plans/{plan['id']}/expenses",
        json={"name": "Trip", "amount": 25000, "kind": "one_time", "startYear": 2027, "category": "travel"},
    )
    assert exp.status_code == 201
    disabled = await auth_client.post(
        f"{FP}/plans/{plan['id']}/expenses",
        json={"name": "Skipped", "amount": 999999, "kind": "one_time", "startYear": 2027, "enabled": False},
    )
    assert disabled.status_code == 201

    years = (await _project(auth_client, plan["id"])).json()["years"]
    y1 = years[1]  # 2027, age 51
    assert y1["futureExpenseNominal"] == 25000.0  # disabled one ignored
    assert y1["liabilityPaymentNominal"] == 12000.0 and y1["liabilitiesEndNominal"] == 96000.0
    assert y1["incomeNominal"] == 120000.0


# ── scenarios ──────────────────────────────────────────────────────────────


async def test_scenario_crud_and_conflicts(auth_client, monkeypatch):
    plan = await make_plan(auth_client)
    created = await add_scenario(auth_client, plan["id"], {"retirementAge": 58}, name="Early")
    assert created["overrides"] == {"schemaVersion": 1, "retirementAge": 58} and created["hasMissingItemRefs"] is False
    base = f"{FP}/plans/{plan['id']}/scenarios"

    assert (await auth_client.get(f"{base}/{created['id']}")).json()["name"] == "Early"
    assert [s["name"] for s in (await auth_client.get(base)).json()] == ["Early"]

    dup = await auth_client.post(base, json={"name": "Early", "overrides": {}})
    assert dup.status_code == 409
    other = await add_scenario(auth_client, plan["id"], {}, name="Other")
    clash = await auth_client.put(f"{base}/{other['id']}", json={"name": "Early", "overrides": {}})
    assert clash.status_code == 409

    upd = await auth_client.put(
        f"{base}/{created['id']}",
        json={"name": "Early v2", "description": "d", "overrides": {"retirementAge": 57, "cashFlow": {"extraMonthlySavings": 5000}}},
    )
    assert upd.status_code == 200
    assert upd.json()["overrides"]["cashFlow"] == {"extraMonthlySavings": 5000.0} and upd.json()["description"] == "d"

    monkeypatch.setattr(get_settings(), "fp_max_scenarios_per_plan", 2)
    assert (await auth_client.post(base, json={"name": "Third", "overrides": {}})).status_code == 409

    assert (await auth_client.delete(f"{base}/{created['id']}")).status_code == 204
    assert (await auth_client.get(f"{base}/{created['id']}")).status_code == 404
    assert (await auth_client.put(f"{base}/{uuid.uuid4()}", json={"name": "x", "overrides": {}})).status_code == 404
    assert (await auth_client.delete(f"{base}/{uuid.uuid4()}")).status_code == 404


@pytest.mark.parametrize(
    "overrides",
    [
        {"schemaVersion": 2},
        {"unknownKey": 1},
        {"retirementAge": 17},
        {"retirementAge": 120},
        {"cashFlow": {"extraMonthlySavings": -1}},
        {"cashFlow": {"incomeIncreasePercent": 1.5}},
        {"cashFlow": {"livingExpenseReductionPercent": 0.95}},
        {"cashFlow": {"mystery": 1}},
        {"retirementIncome": {"targetReductionPercent": -0.1}},
        {"investmentReturn": {"returnShift": 0.3}},
        {"investmentReturn": {"returnShift": -0.2}},
        {"investmentReturn": {"defaultReturnRate": 2}},
        {"cashFlow": {"debtPaydownLumpSum": [{"planItemId": "not-a-uuid", "amount": 1}]}},
        {"cashFlow": {"debtPaydownLumpSum": [{"planItemId": str(uuid.uuid4()), "amount": 1}] * 51}},
    ],
)
async def test_override_structure_validation_422(auth_client, overrides):
    plan = await make_plan(auth_client)
    resp = await auth_client.post(f"{FP}/plans/{plan['id']}/scenarios", json={"name": "bad", "overrides": overrides})
    assert resp.status_code == 422, resp.text


async def test_override_size_cap_422(auth_client, monkeypatch):
    plan = await make_plan(auth_client)
    monkeypatch.setattr("app.schemas.financial_plan.overrides.MAX_OVERRIDES_JSON_BYTES", 20)
    resp = await auth_client.post(
        f"{FP}/plans/{plan['id']}/scenarios", json={"name": "big", "overrides": {"retirementAge": 58, "cashFlow": {"extraMonthlySavings": 1000}}}
    )
    assert resp.status_code == 422 and "limit" in resp.text


async def test_override_business_rules_400_and_404(auth_client):
    plan = await make_plan(auth_client, lifespanAge=90)
    other = await make_plan(auth_client)
    loan = await add_item(auth_client, plan["id"], **liability_body(name="Loan"))
    fund = await add_item(auth_client, plan["id"], name="Fund")
    foreign_plan_item = await add_item(auth_client, other["id"], name="Elsewhere")
    url = f"{FP}/plans/{plan['id']}/scenarios"

    async def post(overrides):
        return await auth_client.post(url, json={"name": f"s-{uuid.uuid4().hex[:6]}", "overrides": overrides})

    assert (await post({"retirementAge": 90})).status_code == 400  # must be < lifespanAge
    assert (await post({"cashFlow": {"incomeIncreaseMonthly": 1, "incomeIncreasePercent": 0.1}})).status_code == 400
    assert (await post({"retirementIncome": {"targetMonthlyIncome": 1, "targetReductionPercent": 0.1}})).status_code == 400
    wrong_kind = await post({"cashFlow": {"debtPaydownLumpSum": [{"planItemId": fund["id"], "amount": 1}]}})
    assert wrong_kind.status_code == 400
    wrong_kind2 = await post({"investmentReturn": {"itemReturns": [{"planItemId": loan["id"], "returnRate": 0.1}]}})
    assert wrong_kind2.status_code == 400
    both = await post(
        {
            "cashFlow": {"extraMonthlyDebtPayment": [{"planItemId": loan["id"], "amount": 1}]},
            "investmentReturn": {"itemReturns": [{"planItemId": loan["id"], "returnRate": 0.1}]},
        }
    )
    assert both.status_code == 400
    other_plan = await post({"investmentReturn": {"itemReturns": [{"planItemId": foreign_plan_item["id"], "returnRate": 0.1}]}})
    assert other_plan.status_code == 400  # own item, but of another plan
    ghost = await post({"cashFlow": {"extraMonthlyDebtPayment": [{"planItemId": str(uuid.uuid4()), "amount": 1}]}})
    assert ghost.status_code == 404

    ok = await post(
        {
            "cashFlow": {"extraMonthlyDebtPayment": [{"planItemId": loan["id"], "amount": 500}]},
            "investmentReturn": {"itemReturns": [{"planItemId": fund["id"], "returnRate": 0.07}]},
        }
    )
    assert ok.status_code == 201
    assert (await auth_client.put(f"{url}/{ok.json()['id']}", json={"name": "ok", "overrides": {"retirementAge": 95}})).status_code == 400


async def test_stale_item_reference_degrades_to_a_warning(auth_client):
    plan = await _golden_plan(auth_client)
    loan = await add_item(auth_client, plan["id"], **liability_body(name="Loan", amount=100000, monthlyPayment=1000, interestRate=0))
    excluded = await add_item(auth_client, plan["id"], **liability_body(name="Quiet", amount=100000, includeOverride=False))
    scn = await add_scenario(
        auth_client,
        plan["id"],
        {"cashFlow": {"extraMonthlyDebtPayment": [
            {"planItemId": loan["id"], "amount": 100}, {"planItemId": excluded["id"], "amount": 100}]}},
    )
    healthy = (await _project(auth_client, plan["id"], {"scenarioId": scn["id"]})).json()
    assert [w for w in healthy["warnings"] if w["code"] == "SCENARIO_ITEM_MISSING"] == []  # excluded != missing

    assert (await auth_client.delete(f"{FP}/plans/{plan['id']}/items/{loan['id']}")).status_code == 204
    stale = (await _project(auth_client, plan["id"], {"scenarioId": scn["id"]}))
    assert stale.status_code == 200
    assert {"code": "SCENARIO_ITEM_MISSING", "planItemId": loan["id"]} in stale.json()["warnings"]
    listed = (await auth_client.get(f"{FP}/plans/{plan['id']}/scenarios")).json()[0]
    assert listed["hasMissingItemRefs"] is True


# ── compare ────────────────────────────────────────────────────────────────


async def test_compare_runs_and_deltas(auth_client):
    plan = await _golden_plan(auth_client)
    early = await add_scenario(auth_client, plan["id"], {"retirementAge": 61}, name="Later")
    poor = await add_scenario(auth_client, plan["id"], {"retirementIncome": {"targetMonthlyIncome": 60000}}, name="Lavish")
    url = f"{FP}/plans/{plan['id']}/compare"
    resp = await auth_client.post(url, json={"includeBase": True, "scenarioIds": [early["id"], poor["id"]], "asOfDate": AS_OF})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["asOfDate"] == AS_OF
    assert [r["label"] for r in body["runs"]] == ["Base", "Later", "Lavish"]
    assert body["runs"][0]["scenarioId"] is None and body["runs"][1]["scenarioId"] == early["id"]
    assert set(body["runs"][0]["years"][0]) == {"year", "age", "assetsEndReal", "assetsEndNominal", "netWorthEndReal"}
    assert body["runs"][0]["summary"]["meetsTarget"] is True and body["runs"][2]["summary"]["meetsTarget"] is False

    deltas = {d["scenarioId"]: d["vsBase"] for d in body["deltas"]}
    assert set(deltas) == {early["id"], poor["id"]}
    lavish = deltas[poor["id"]]
    assert lavish["retirementAge"] == 60 and lavish["shortfallRealDelta"] > 0 and lavish["endingBalanceRealDelta"] < 0
    assert lavish["depletionAgeDelta"] is None  # base never depletes -> no age delta
    assert deltas[early["id"]]["retirementAge"] == 61 and isinstance(lavish["fundedRatioDelta"], float)


async def test_compare_without_base_and_with_no_scenarios(auth_client):
    plan = await _golden_plan(auth_client)
    scn = await add_scenario(auth_client, plan["id"], {"retirementAge": 61})
    url = f"{FP}/plans/{plan['id']}/compare"
    nobase = (await auth_client.post(url, json={"includeBase": False, "scenarioIds": [scn["id"]], "asOfDate": AS_OF})).json()
    assert [r["label"] for r in nobase["runs"]] == [scn["name"]] and len(nobase["deltas"]) == 1
    only_base = (await auth_client.post(url, json={"asOfDate": AS_OF})).json()
    assert [r["label"] for r in only_base["runs"]] == ["Base"] and only_base["deltas"] == []


async def test_compare_depletion_age_delta(auth_client):
    await _dob(auth_client)
    plan = await make_plan(
        auth_client, retirementAge=60, lifespanAge=65, inflationRate=0, defaultReturnRate=0,
        currentLivingExpenseMonthly=0, retirementExpenseMode="amount", retirementExpenseAmountMonthly=10000,
    )
    await add_item(auth_client, plan["id"], name="Fund", amount=300000, returnRate=0)
    scn = await add_scenario(auth_client, plan["id"], {"retirementIncome": {"targetMonthlyIncome": 20000}})
    out = (await auth_client.post(f"{FP}/plans/{plan['id']}/compare", json={"scenarioIds": [scn["id"]], "asOfDate": AS_OF})).json()
    base_dep, scn_dep = out["runs"][0]["summary"]["depletionAge"], out["runs"][1]["summary"]["depletionAge"]
    assert base_dep is not None and scn_dep is not None
    assert out["deltas"][0]["vsBase"]["depletionAgeDelta"] == scn_dep - base_dep


async def test_compare_validation(auth_client):
    plan = await _golden_plan(auth_client)
    other_plan = await make_plan(auth_client)
    foreign = await add_scenario(auth_client, other_plan["id"])
    scns = [(await add_scenario(auth_client, plan["id"])) for _ in range(6)]
    url = f"{FP}/plans/{plan['id']}/compare"
    assert (await auth_client.post(url, json={"scenarioIds": [s["id"] for s in scns]})).status_code == 422  # > 5
    assert (await auth_client.post(url, json={"scenarioIds": [scns[0]["id"]] * 2})).status_code == 422  # not distinct
    assert (await auth_client.post(url, json={"scenarioIds": [foreign["id"]]})).status_code == 404  # other plan's
    assert (await auth_client.post(url, json={"scenarioIds": [str(uuid.uuid4())]})).status_code == 404
    assert (await auth_client.post(url, json={"asOfDate": AS_OF})).status_code == 200  # a valid body is fine


async def test_compare_surfaces_engine_errors(auth_client):
    plan = await make_plan(auth_client)  # no DOB
    resp = await auth_client.post(f"{FP}/plans/{plan['id']}/compare", json={})
    assert resp.status_code == 422 and resp.json()["detail"]["code"] == "DOB_REQUIRED"


# ── solver ─────────────────────────────────────────────────────────────────


def _solve(client, plan_id, lever, **extra):
    return client.post(f"{FP}/plans/{plan_id}/solve", json={"lever": lever, "params": {"asOfDate": AS_OF}, **extra})


@pytest.mark.parametrize(
    ("lever", "unit"),
    [
        ("retirement_age", "age"),
        ("extra_monthly_savings", "thb_per_month"),
        ("income_increase", "thb_per_month"),
        ("max_sustainable_income", "thb_per_month"),
        ("required_return", "rate"),
    ],
)
async def test_every_lever_solves_and_the_saved_scenario_reproduces_the_answer(auth_client, lever, unit):
    plan = await _needy_plan(auth_client)
    resp = await _solve(auth_client, plan["id"], lever, saveAsScenario={"name": "Saved"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["lever"] == lever and body["unit"] == unit
    assert {"status", "value", "baselineValue", "iterations", "evaluations", "tolerance", "reason",
            "confirmedSummary", "closest", "warnings", "savedScenarioId"} <= set(body)
    assert body["status"] == "solved", body
    assert body["confirmedSummary"]["meetsTarget"] is True and body["closest"] is None
    assert body["evaluations"] >= body["iterations"] > 0

    assert body["savedScenarioId"]
    proj = (await _project(auth_client, plan["id"], {"scenarioId": body["savedScenarioId"]})).json()
    assert proj["summary"]["meetsTarget"] is True  # the stored scenario meets the target

    if lever == "max_sustainable_income":
        assert body["targetReduction"] == pytest.approx(70000 - body["value"])
    else:
        assert body["targetReduction"] is None


async def test_retirement_age_solution_is_the_smallest_feasible_age(auth_client):
    plan = await _needy_plan(auth_client)
    solved = (await _solve(auth_client, plan["id"], "retirement_age")).json()
    age = int(solved["value"])
    assert age > plan["retirementAge"] and solved["baselineValue"] == 60.0
    ok = (await _project(auth_client, plan["id"], {"overrides": {"retirementAge": age}})).json()
    worse = (await _project(auth_client, plan["id"], {"overrides": {"retirementAge": age - 1}})).json()
    assert ok["summary"]["meetsTarget"] is True and worse["summary"]["meetsTarget"] is False


async def test_solve_already_met_and_unreachable(auth_client):
    plan = await _golden_plan(auth_client)
    met = (await _solve(auth_client, plan["id"], "extra_monthly_savings", saveAsScenario={"name": "Zero"})).json()
    assert met["status"] == "already_met" and met["value"] == 0.0 and met["savedScenarioId"]

    await _dob(auth_client, "1966-01-01")
    hopeless = await make_plan(
        auth_client, retirementAge=60, lifespanAge=120, inflationRate=0, defaultReturnRate=0,
        retirementExpenseMode="amount", retirementExpenseAmountMonthly=50000000,
    )
    out = (await _solve(auth_client, hopeless["id"], "required_return", saveAsScenario={"name": "NoSave"})).json()
    assert out["status"] == "unreachable" and out["reason"] == "cap_reached"
    assert out["value"] is None and out["savedScenarioId"] is None and out["confirmedSummary"] is None
    assert out["closest"]["unmetNeedReal"] > 0
    assert (await auth_client.get(f"{FP}/plans/{hopeless['id']}/scenarios")).json() == []  # nothing persisted

    nothing = (await _solve(auth_client, hopeless["id"], "max_sustainable_income")).json()
    assert nothing["status"] == "solved" and nothing["value"] == 0.0  # no assets: nothing can be drawn


async def test_solve_base_scenario_is_applied_first(auth_client):
    plan = await _needy_plan(auth_client)
    base_scn = await add_scenario(auth_client, plan["id"], {"cashFlow": {"extraMonthlySavings": 10000}}, name="Base+")
    plain = (await _solve(auth_client, plan["id"], "income_increase")).json()
    with_base = (await _solve(auth_client, plan["id"], "income_increase", baseScenarioId=base_scn["id"])).json()
    assert 0 < with_base["value"] < plain["value"]  # the extra savings already covers part of the gap

    saved = (
        await _solve(auth_client, plan["id"], "retirement_age", baseScenarioId=base_scn["id"], saveAsScenario={"name": "Merged"})
    ).json()
    stored = (await auth_client.get(f"{FP}/plans/{plan['id']}/scenarios/{saved['savedScenarioId']}")).json()["overrides"]
    assert stored["cashFlow"]["extraMonthlySavings"] == 10000.0 and "retirementAge" in stored


async def test_solve_save_conflicts_and_save_rules(auth_client, monkeypatch):
    plan = await _needy_plan(auth_client)
    await add_scenario(auth_client, plan["id"], {}, name="Taken")
    clash = await _solve(auth_client, plan["id"], "retirement_age", saveAsScenario={"name": "Taken"})
    assert clash.status_code == 409  # detected before any work is done

    pct = await add_scenario(auth_client, plan["id"], {"cashFlow": {"incomeIncreasePercent": 0.1}}, name="Pct")
    resp = await _solve(auth_client, plan["id"], "income_increase", baseScenarioId=pct["id"], saveAsScenario={"name": "X"})
    assert resp.status_code == 400  # exclusive with incomeIncreaseMonthly

    target = await add_scenario(auth_client, plan["id"], {"retirementIncome": {"targetReductionPercent": 0.9}}, name="Cut")
    saved = await _solve(auth_client, plan["id"], "max_sustainable_income", baseScenarioId=target["id"], saveAsScenario={"name": "MaxInc"})
    assert saved.status_code == 200
    stored = (await auth_client.get(f"{FP}/plans/{plan['id']}/scenarios/{saved.json()['savedScenarioId']}")).json()["overrides"]
    assert "targetReductionPercent" not in stored["retirementIncome"] and "targetMonthlyIncome" in stored["retirementIncome"]


async def test_solve_unknown_scenarios_and_validation(auth_client):
    plan = await _needy_plan(auth_client)
    assert (await _solve(auth_client, plan["id"], "retirement_age", baseScenarioId=str(uuid.uuid4()))).status_code == 404
    assert (await auth_client.post(f"{FP}/plans/{plan['id']}/solve", json={"lever": "luck"})).status_code == 422
    assert (await auth_client.post(f"{FP}/plans/{plan['id']}/solve", json={})).status_code == 422
    assert (await auth_client.post(f"{FP}/plans/{plan['id']}/solve", json={"lever": "retirement_age", "x": 1})).status_code == 422
    # engine preconditions surface as structured 422 from the solver too (as-of before the DOB)
    resp = await _solve_with_date(auth_client, plan["id"], "1800-01-01")
    assert resp.status_code == 422 and resp.json()["detail"]["code"] == "DOB_IN_FUTURE"


def _solve_with_date(client, plan_id, as_of):
    return client.post(f"{FP}/plans/{plan_id}/solve", json={"lever": "retirement_age", "params": {"asOfDate": as_of}})


async def test_solver_timeout_reports_unreachable_timeout(auth_client, monkeypatch):
    plan = await _needy_plan(auth_client)
    monkeypatch.setattr(get_settings(), "fp_solver_timeout_seconds", -1.0)
    body = (await _solve(auth_client, plan["id"], "extra_monthly_savings")).json()
    assert body["status"] == "unreachable" and body["reason"] == "timeout" and body["value"] is None


# ── rate limiting ──────────────────────────────────────────────────────────


async def test_solve_and_compare_are_rate_limited_per_user(auth_client, fake_redis, monkeypatch):
    plan = await _needy_plan(auth_client)
    counter = {"n": 0}

    async def fake_eval(script, numkeys, key, window):
        counter["n"] += 1
        return counter["n"]

    fake_redis.eval.side_effect = fake_eval
    monkeypatch.setattr(get_settings(), "fp_solver_rate_per_min", 2)
    assert (await _solve(auth_client, plan["id"], "retirement_age")).status_code == 200
    assert (await _solve(auth_client, plan["id"], "retirement_age")).status_code == 200
    limited = await _solve(auth_client, plan["id"], "retirement_age")
    assert limited.status_code == 429 and limited.headers["retry-after"] == "60"
    calls = fake_redis.eval.call_args_list
    assert all(c.args[2].startswith("fp:rl:solve:") and c.args[3] == 60 and c.args[1] == 1 for c in calls)
    assert "INCR" in calls[0].args[0] and "EXPIRE" in calls[0].args[0]  # one atomic script

    counter["n"] = 0
    monkeypatch.setattr(get_settings(), "fp_compare_rate_per_min", 1)
    assert (await auth_client.post(f"{FP}/plans/{plan['id']}/compare", json={"asOfDate": AS_OF})).status_code == 200
    assert (await auth_client.post(f"{FP}/plans/{plan['id']}/compare", json={"asOfDate": AS_OF})).status_code == 429

    counter["n"] = 0
    monkeypatch.setattr(get_settings(), "fp_projection_rate_per_min", 1)
    assert (await _project(auth_client, plan["id"])).status_code == 200
    assert (await _project(auth_client, plan["id"])).status_code == 429


async def test_rate_limiter_fails_closed_when_redis_is_down(auth_client, fake_redis):
    plan = await _needy_plan(auth_client)
    fake_redis.eval.side_effect = RedisError("boom")
    resp = await _solve(auth_client, plan["id"], "retirement_age")
    assert resp.status_code == 503 and "unavailable" in resp.json()["detail"]


def test_saving_a_solution_outside_the_override_range_is_a_400():
    from decimal import Decimal

    from fastapi import HTTPException

    from app.engine import SolveOutcome
    from app.services.financial_plan.solver_service import _overrides_with_solution

    outcome = SolveOutcome(
        lever="required_return", status="solved", unit="rate", override_value=Decimal("0.2")
    )
    with pytest.raises(HTTPException) as exc:
        _overrides_with_solution({"investmentReturn": {"returnShift": 0.2}}, "required_return", outcome)
    assert exc.value.status_code == 400
