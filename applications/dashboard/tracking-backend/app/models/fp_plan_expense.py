from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base
from app.models.fp_base import FpExpenseFieldsMixin, FpIdentityMixin, expense_checks


class FpPlanExpense(FpIdentityMixin, FpExpenseFieldsMixin, Base):
    """`fp_plan_expense` - a plan-owned snapshot of a future expense. When it
    came from the library ``source_expense_id`` points at the template
    (ON DELETE SET NULL: deleting a template never touches plans)."""

    __tablename__ = "fp_plan_expense"
    __table_args__ = (
        Index("ix_fp_plan_expense_plan", "plan_id"),
        Index(
            "uq_fp_plan_expense_plan_source",
            "plan_id",
            "source_expense_id",
            unique=True,
            postgresql_where=text("source_expense_id IS NOT NULL"),
        ),
        *expense_checks("fp_plan_expense"),
    )

    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("fp_plan.id", ondelete="CASCADE"), nullable=False
    )
    source_expense_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("fp_expense_template.id", ondelete="SET NULL"), nullable=True
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
