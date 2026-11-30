"""Small shared helpers for the financial-plan services."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

try:  # tzdata is pinned in requirements; fall back to a fixed UTC+7 offset.
    from zoneinfo import ZoneInfo

    _BANGKOK: Any = ZoneInfo("Asia/Bangkok")
except Exception:  # pragma: no cover - platform without tz database
    _BANGKOK = timezone(timedelta(hours=7))

_Q4 = Decimal("0.0001")


def today_bangkok() -> date:
    """The service default as-of date (the engine itself has no clock)."""
    return datetime.now(_BANGKOK).date()


def q4(value: Decimal) -> Decimal:
    return value.quantize(_Q4, rounding=ROUND_HALF_UP)


def slot_label(year: int, quarter: int) -> str:
    """Same label the tracking grid uses, e.g. ``2026-Q3``."""
    return f"{year}-Q{quarter}"


async def count_where(db: AsyncSession, model: type, *conditions: Any) -> int:
    stmt = select(func.count()).select_from(model).where(*conditions)
    return int((await db.execute(stmt)).scalar_one())


_UNIQUE_VIOLATION = "23505"
_FK_VIOLATION = "23503"


def _sqlstate(exc: IntegrityError) -> str | None:
    orig = exc.orig
    return getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)


def _integrity_to_http(exc: IntegrityError, duplicate_message: str):
    """Only a unique violation (23505) means "duplicate"; anything else must
    not be mislabelled with the caller's duplicate-name message."""
    from .errors import FpError, conflict

    state = _sqlstate(exc)
    if state == _UNIQUE_VIOLATION:
        return conflict(duplicate_message)
    if state == _FK_VIOLATION:
        return conflict("A referenced record no longer exists")
    return FpError(422, "The data violates a database constraint")


async def commit_or_conflict(db: AsyncSession, message: str) -> None:
    """Commit; a unique-violation race becomes a 409 with ``message``, other
    integrity errors a generic 409/422, always after a rollback."""
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise _integrity_to_http(exc, message) from exc


async def flush_or_conflict(db: AsyncSession, message: str) -> None:
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise _integrity_to_http(exc, message) from exc


def column_values(obj: Any, exclude: Iterable[str] = ()) -> dict[str, Any]:
    """Column-name -> value for cloning an ORM row (id/timestamps excluded)."""
    skip = {"id", "created_at", "updated_at", *exclude}
    return {c.name: getattr(obj, c.name) for c in obj.__table__.columns if c.name not in skip}

