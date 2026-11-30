from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, Numeric, SmallInteger, String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base
from app.models.fp_base import FpIdentityMixin


class FpPlanIncomeStream(FpIdentityMixin, Base):
    """`fp_plan_income_stream` - a monthly income source (today's money) that
    is active for years whose starting age lies in ``[start_age, end_age)``."""

    __tablename__ = "fp_plan_income_stream"
    __table_args__ = (
        Index("ix_fp_plan_income_stream_plan", "plan_id", "order_index"),
        CheckConstraint(
            "amount_monthly >= 0 AND amount_monthly <= 1000000000000", name="ck_fp_plan_income_amount"
        ),
        CheckConstraint(
            "start_age IS NULL OR (start_age >= 0 AND start_age <= 120)", name="ck_fp_plan_income_start_age"
        ),
        CheckConstraint("end_mode IN ('retirement', 'age', 'lifespan')", name="ck_fp_plan_income_end_mode"),
        CheckConstraint(
            "(end_mode = 'age' AND end_age IS NOT NULL AND end_age >= 0 AND end_age <= 120 "
            "AND (start_age IS NULL OR end_age > start_age)) OR (end_mode <> 'age' AND end_age IS NULL)",
            name="ck_fp_plan_income_end_age",
        ),
        CheckConstraint(
            "real_growth_rate >= -0.5 AND real_growth_rate <= 0.5", name="ck_fp_plan_income_growth"
        ),
    )

    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("fp_plan.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    amount_monthly: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    start_age: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    end_mode: Mapped[str] = mapped_column(String(12), nullable=False, server_default=text("'retirement'"))
    end_age: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    real_growth_rate: Mapped[Decimal] = mapped_column(
        Numeric(9, 6), nullable=False, server_default=text("0")
    )
    order_index: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
