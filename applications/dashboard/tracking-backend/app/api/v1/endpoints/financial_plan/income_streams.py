from __future__ import annotations

import uuid

from fastapi import APIRouter, Response

from app.models.fp_plan_income_stream import FpPlanIncomeStream
from app.schemas.financial_plan.income_stream import IncomeStreamInput, IncomeStreamOut
from app.services.financial_plan import stream_service

from .deps import DB, UserId

router = APIRouter(prefix="/plans/{plan_id}/income-streams", tags=["Financial Plan - Income Streams"])


@router.get("", response_model=list[IncomeStreamOut])
async def list_streams(plan_id: uuid.UUID, user_id: UserId, db: DB) -> list[FpPlanIncomeStream]:
    return await stream_service.list_streams(db, user_id, plan_id)


@router.post("", response_model=IncomeStreamOut, status_code=201)
async def create_stream(plan_id: uuid.UUID, body: IncomeStreamInput, user_id: UserId, db: DB) -> FpPlanIncomeStream:
    return await stream_service.create_stream(db, user_id, plan_id, body)


@router.put("/{stream_id}", response_model=IncomeStreamOut)
async def update_stream(
    plan_id: uuid.UUID, stream_id: uuid.UUID, body: IncomeStreamInput, user_id: UserId, db: DB
) -> FpPlanIncomeStream:
    return await stream_service.update_stream(db, user_id, plan_id, stream_id, body)


@router.delete("/{stream_id}", status_code=204, response_model=None)
async def delete_stream(plan_id: uuid.UUID, stream_id: uuid.UUID, user_id: UserId, db: DB) -> Response:
    await stream_service.delete_stream(db, user_id, plan_id, stream_id)
    return Response(status_code=204)
