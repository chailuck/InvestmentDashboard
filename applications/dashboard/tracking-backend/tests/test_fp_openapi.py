"""Contract guard: the generated OpenAPI document exposes every financial-plan
route and the response/request schemas the frontend codes against."""

from __future__ import annotations

from .fp_helpers import FP

EXPECTED_SCHEMAS = {
    "ProfileIn", "ProfileOut", "ExpenseInput", "ExpenseTemplateOut", "ExpenseTemplateList", "PlanExpenseInput",
    "PlanExpenseOut", "PlanInput", "PlanUpdate", "PlanDetail", "PlanList", "PlanSummary", "CopyPlanIn",
    "TypeRuleOut", "TypeRulesPut", "PlanItemInput", "PlanItemOut", "ImportTrackingSetIn", "ImportTrackingSetOut",
    "RefreshOut", "IncomeStreamInput", "IncomeStreamOut", "ScenarioInput", "ScenarioOut", "Overrides",
    "ProjectionRequest", "ProjectionResult", "CompareRequest", "CompareResult", "SolveRequest", "SolveResult",
}


async def test_openapi_documents_every_financial_plan_route_and_schema(client):
    resp = await client.get("/api/openapi.json")
    assert resp.status_code == 200
    spec = resp.json()
    paths = {p for p in spec["paths"] if p.startswith(FP + "/")}
    assert len(paths) == 25  # distinct URL templates (42 operations)
    operations = sum(len([m for m in spec["paths"][p] if m in {"get", "post", "put", "delete"}]) for p in paths)
    assert operations == 42
    assert EXPECTED_SCHEMAS <= set(spec["components"]["schemas"])


async def test_projection_response_schema_is_camel_case(client):
    spec = (await client.get("/api/openapi.json")).json()
    props = spec["components"]["schemas"]["ProjectionResult"]["properties"]
    assert {"planId", "scenarioId", "asOfDate", "currentAge", "retirementAge", "lifespanAge", "inflationRate",
            "summary", "years", "warnings", "inputsEcho"} == set(props)
    year = spec["components"]["schemas"]["YearOut"]["properties"]
    assert {"incomeNominal", "assetsEndReal", "deflator", "byItem"} <= set(year)
