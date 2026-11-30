"""Personal Financial Plan routers (ADR-028), mounted by ``app/api/v1/router.py``
at ``/api/v1/tracking/financial-plan``."""

from fastapi import APIRouter

from . import (
    expense_templates,
    income_streams,
    items,
    plan_expenses,
    plans,
    profile,
    projection,
    scenarios,
    solve,
)

router = APIRouter(prefix="/financial-plan")

router.include_router(profile.router)
router.include_router(expense_templates.router)
router.include_router(plans.router)
router.include_router(items.router)
router.include_router(income_streams.router)
router.include_router(plan_expenses.router)
router.include_router(projection.router)
router.include_router(scenarios.router)
router.include_router(solve.router)
