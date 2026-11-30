"""Plan income streams (salary, pension, rental ...)."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.models.fp_plan_income_stream import FpPlanIncomeStream
from app.schemas.financial_plan.income_stream import IncomeStreamInput

from .common import commit_or_conflict, count_where
from .errors import conflict
from .ownership import get_plan_or_404, get_stream_or_404

_log = get_logger("fp.streams")

_FIELDS = ("name", "amount_monthly", "start_age", "end_mode", "end_age", "real_growth_rate")


async def list_streams(db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID) -> list[FpPlanIncomeStream]:
    plan = await get_plan_or_404(db, plan_id, user_id)
    return list(
        (
            await db.execute(
                select(FpPlanIncomeStream)
                .where(FpPlanIncomeStream.plan_id == plan.id, FpPlanIncomeStream.user_id == user_id)
                .order_by(FpPlanIncomeStream.order_index, FpPlanIncomeStream.created_at, FpPlanIncomeStream.id)
            )
        ).scalars()
    )


async def create_stream(
    db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID, data: IncomeStreamInput
) -> FpPlanIncomeStream:
    # Row lock serialises concurrent creates so the cap check cannot be raced.
    plan = await get_plan_or_404(db, plan_id, user_id, for_update=True)
    if await count_where(db, FpPlanIncomeStream, FpPlanIncomeStream.plan_id == plan.id) >= get_settings().fp_max_streams_per_plan:
        raise conflict("Income stream limit reached")
    next_order = (
        await db.execute(select(func.max(FpPlanIncomeStream.order_index)).where(FpPlanIncomeStream.plan_id == plan.id))
    ).scalar_one_or_none()
    stream = FpPlanIncomeStream(
        user_id=user_id,
        plan_id=plan.id,
        order_index=0 if next_order is None else int(next_order) + 1,
        **{f: getattr(data, f) for f in _FIELDS},
    )
    db.add(stream)
    await commit_or_conflict(db, "Income stream conflicts with an existing one")
    await db.refresh(stream)
    _log.info("fp income stream created", plan_id=str(plan.id), stream_id=str(stream.id))
    return stream


async def update_stream(
    db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID, stream_id: uuid.UUID, data: IncomeStreamInput
) -> FpPlanIncomeStream:
    plan = await get_plan_or_404(db, plan_id, user_id)
    stream = await get_stream_or_404(db, stream_id, plan)
    for field in _FIELDS:
        setattr(stream, field, getattr(data, field))
    await commit_or_conflict(db, "Income stream conflicts with an existing one")
    await db.refresh(stream)
    _log.info("fp income stream updated", plan_id=str(plan.id), stream_id=str(stream.id))
    return stream


async def delete_stream(db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID, stream_id: uuid.UUID) -> None:
    plan = await get_plan_or_404(db, plan_id, user_id)
    stream = await get_stream_or_404(db, stream_id, plan)
    await db.delete(stream)
    await db.commit()
    _log.info("fp income stream deleted", plan_id=str(plan.id), stream_id=str(stream_id))
