from __future__ import annotations

import uuid

from fastapi import APIRouter, Response

from app.models.fp_scenario import FpScenario
from app.schemas.financial_plan.scenario import ScenarioInput, ScenarioOut
from app.services.financial_plan import scenario_service

from .deps import DB, UserId

router = APIRouter(prefix="/plans/{plan_id}/scenarios", tags=["Financial Plan - Scenarios"])


def _out(scenario: FpScenario, missing_refs: bool = False) -> ScenarioOut:
    model = ScenarioOut.model_validate(scenario)
    model.has_missing_item_refs = missing_refs
    return model


@router.get("", response_model=list[ScenarioOut])
async def list_scenarios(plan_id: uuid.UUID, user_id: UserId, db: DB) -> list[ScenarioOut]:
    return [_out(s, missing) for s, missing in await scenario_service.list_scenarios(db, user_id, plan_id)]


@router.post("", response_model=ScenarioOut, status_code=201)
async def create_scenario(plan_id: uuid.UUID, body: ScenarioInput, user_id: UserId, db: DB) -> ScenarioOut:
    return _out(await scenario_service.create_scenario(db, user_id, plan_id, body))


@router.get("/{scenario_id}", response_model=ScenarioOut)
async def get_scenario(plan_id: uuid.UUID, scenario_id: uuid.UUID, user_id: UserId, db: DB) -> ScenarioOut:
    scenario, missing = await scenario_service.get_scenario(db, user_id, plan_id, scenario_id)
    return _out(scenario, missing)


@router.put("/{scenario_id}", response_model=ScenarioOut)
async def update_scenario(
    plan_id: uuid.UUID, scenario_id: uuid.UUID, body: ScenarioInput, user_id: UserId, db: DB
) -> ScenarioOut:
    return _out(await scenario_service.update_scenario(db, user_id, plan_id, scenario_id, body))


@router.delete("/{scenario_id}", status_code=204, response_model=None)
async def delete_scenario(plan_id: uuid.UUID, scenario_id: uuid.UUID, user_id: UserId, db: DB) -> Response:
    await scenario_service.delete_scenario(db, user_id, plan_id, scenario_id)
    return Response(status_code=204)
