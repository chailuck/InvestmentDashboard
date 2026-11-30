"""Shared column mixins + CHECK builders for the Personal Financial Plan
tables (`fp_*`, ADR-028).

Conventions (mirror the `ft_*` models): UUID pk with DB-side
``uuid_generate_v4()``, opaque ``user_id`` (no FK to ``users`` - this service
is a bounded context), timezone-aware ``created_at`` / ``updated_at``. Money is
``Numeric(19, 4)``; rates are decimal fractions ``Numeric(9, 6)``.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Numeric,
    SmallInteger,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

EXPENSE_CATEGORIES = ("education", "housing", "health", "travel", "family", "vehicle", "other")
EXPENSE_FREQUENCIES = ("monthly", "quarterly", "annual", "every_n_years")


def _in_list(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class FpIdentityMixin:
    """id + opaque user_id + timestamps shared by every fp_ table except
    ``fp_user_profile`` (whose pk is the user id itself)."""

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("uuid_generate_v4()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class FpExpenseFieldsMixin:
    """Content columns shared by ``fp_expense_template`` and ``fp_plan_expense``
    (a plan snapshot is a verbatim copy of a template's content)."""

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str] = mapped_column(String(50), nullable=False, server_default=text("'other'"))
    amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    start_year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    end_year: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    frequency: Mapped[str | None] = mapped_column(String(16), nullable=True)
    interval_years: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    real_growth_rate: Mapped[Decimal] = mapped_column(
        Numeric(9, 6), nullable=False, server_default=text("0")
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)


EXPENSE_CONTENT_FIELDS = (
    "name",
    "category",
    "amount",
    "kind",
    "start_year",
    "end_year",
    "frequency",
    "interval_years",
    "real_growth_rate",
    "note",
)


def expense_checks(prefix: str) -> tuple[CheckConstraint, ...]:
    """The identical CHECK set for both expense tables (names prefixed so they
    are unique per table)."""
    return (
        CheckConstraint(_in_list("category", EXPENSE_CATEGORIES), name=f"ck_{prefix}_category"),
        CheckConstraint("amount >= 0 AND amount <= 1000000000000", name=f"ck_{prefix}_amount"),
        CheckConstraint("kind IN ('one_time', 'recurring')", name=f"ck_{prefix}_kind"),
        CheckConstraint("start_year >= 1900 AND start_year <= 2200", name=f"ck_{prefix}_start_year"),
        CheckConstraint(
            "(kind = 'one_time' AND end_year IS NULL) OR "
            "(kind = 'recurring' AND end_year IS NOT NULL AND end_year >= start_year)",
            name=f"ck_{prefix}_end_year",
        ),
        CheckConstraint(
            "(kind = 'one_time' AND frequency IS NULL) OR "
            f"(kind = 'recurring' AND {_in_list('frequency', EXPENSE_FREQUENCIES)})",
            name=f"ck_{prefix}_frequency",
        ),
        CheckConstraint(
            "(frequency = 'every_n_years' AND interval_years >= 2 AND interval_years <= 50) OR "
            "(COALESCE(frequency, '') <> 'every_n_years' AND interval_years IS NULL)",
            name=f"ck_{prefix}_interval_years",
        ),
        CheckConstraint(
            "real_growth_rate >= -0.5 AND real_growth_rate <= 0.5",
            name=f"ck_{prefix}_real_growth_rate",
        ),
    )
