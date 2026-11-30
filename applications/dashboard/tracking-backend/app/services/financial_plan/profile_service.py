"""Personal facts (date of birth). DOB is PII: returned only to its owner and
never logged."""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.engine import age_on
from app.models.fp_user_profile import FpUserProfile

from .common import today_bangkok
from .errors import precondition_failed

_log = get_logger("fp.profile")

MIN_DOB = date(1900, 1, 1)
MAX_AGE = 110


async def get_dob(db: AsyncSession, user_id: uuid.UUID) -> date | None:
    return (
        await db.execute(select(FpUserProfile.date_of_birth).where(FpUserProfile.user_id == user_id))
    ).scalar_one_or_none()


def validate_dob(dob: date, today: date) -> None:
    if dob > today:
        raise precondition_failed("DOB_IN_FUTURE", "Date of birth cannot be in the future")
    if dob < MIN_DOB or age_on(dob, today) > MAX_AGE:
        raise precondition_failed("DOB_INVALID", f"Date of birth must be on/after 1900-01-01 and age at most {MAX_AGE}")


async def get_profile(db: AsyncSession, user_id: uuid.UUID) -> tuple[date | None, int | None]:
    dob = await get_dob(db, user_id)
    return dob, (age_on(dob, today_bangkok()) if dob is not None else None)


async def put_profile(db: AsyncSession, user_id: uuid.UUID, dob: date | None) -> tuple[date | None, int | None]:
    today = today_bangkok()
    if dob is not None:
        validate_dob(dob, today)
    stmt = pg_insert(FpUserProfile).values(user_id=user_id, date_of_birth=dob)
    stmt = stmt.on_conflict_do_update(
        index_elements=[FpUserProfile.user_id], set_={"date_of_birth": dob, "updated_at": func.now()}
    )
    await db.execute(stmt)
    await db.commit()
    _log.info("fp profile saved", dob_set=dob is not None)
    return dob, (age_on(dob, today) if dob is not None else None)
