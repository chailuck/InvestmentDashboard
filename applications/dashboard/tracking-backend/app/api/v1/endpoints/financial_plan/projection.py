from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.schemas.financial_plan.projection import (
    CompareRequest,
    CompareResult,
    ProjectionRequest,
    ProjectionResult,
)
from app.services.financial_plan import projection_service

from .deps import DB, UserId, rate_limited

router = APIRouter(prefix="/plans/{plan_id}", tags=["Financial Plan - Projection"])


@router.post(
    "/projection",
    response_model=ProjectionResult,
    response_model_exclude_unset=True,  # byItem / savingsPoolEndNominal only with ?detail=items
    dependencies=[Depends(rate_limited("projection", "fp_projection_rate_per_min"))],
)
async def project(
    plan_id: uuid.UUID,
    user_id: UserId,
    db: DB,
    body: ProjectionRequest | None = None,
    detail: Annotated[str | None, Query(pattern="^items$")] = None,
) -> ProjectionResult:
    """Read-only despite POST (the body carries unsaved what-if overrides)."""
    return await projection_service.project_plan(
        db, user_id, plan_id, body or ProjectionRequest(), detail_items=detail == "items"
    )


@router.post(
    "/compare",
    response_model=CompareResult,
    dependencies=[Depends(rate_limited("compare", "fp_compare_rate_per_min"))],
)
async def compare(plan_id: uuid.UUID, body: CompareRequest, user_id: UserId, db: DB) -> CompareResult:
    return await projection_service.compare_plan(db, user_id, plan_id, body)
