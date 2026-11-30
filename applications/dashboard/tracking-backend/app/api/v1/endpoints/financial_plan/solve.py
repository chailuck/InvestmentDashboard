from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends

from app.schemas.financial_plan.solve import SolveRequest, SolveResult
from app.services.financial_plan import solver_service

from .deps import DB, UserId, rate_limited

router = APIRouter(prefix="/plans/{plan_id}", tags=["Financial Plan - Solver"])


@router.post(
    "/solve",
    response_model=SolveResult,
    dependencies=[Depends(rate_limited("solve", "fp_solver_rate_per_min"))],
)
async def solve(plan_id: uuid.UUID, body: SolveRequest, user_id: UserId, db: DB) -> SolveResult:
    """Pure/read-only unless ``saveAsScenario`` is supplied."""
    return await solver_service.solve_plan(db, user_id, plan_id, body)
