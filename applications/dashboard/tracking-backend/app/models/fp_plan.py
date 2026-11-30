from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base
from app.models.fp_base import FpIdentityMixin


class FpPlan(FpIdentityMixin, Base):
    """`fp_plan` - an independent financial plan (aggregate root). All
    assumptions are in today's money; rates are decimal fractions."""

    __tablename__ = "fp_plan"
    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_fp_plan_user_name"),
        CheckConstraint("retirement_age >= 18 AND retirement_age <= 100", name="ck_fp_plan_retirement_age"),
        CheckConstraint("lifespan_age >= 30 AND lifespan_age <= 120", name="ck_fp_plan_lifespan_age"),
        CheckConstraint("lifespan_age > retirement_age", name="ck_fp_plan_lifespan_gt_retirement"),
        CheckConstraint("inflation_rate >= -0.05 AND inflation_rate <= 0.30", name="ck_fp_plan_inflation"),
        CheckConstraint(
            "default_return_rate >= -0.5 AND default_return_rate <= 1.0", name="ck_fp_plan_default_return"
        ),
        CheckConstraint(
            "current_living_expense_monthly >= 0 AND current_living_expense_monthly <= 1000000000000",
            name="ck_fp_plan_living_expense",
        ),
        CheckConstraint("retirement_expense_mode IN ('ratio', 'amount')", name="ck_fp_plan_expense_mode"),
        CheckConstraint(
            "retirement_expense_ratio >= 0 AND retirement_expense_ratio <= 5", name="ck_fp_plan_expense_ratio"
        ),
        CheckConstraint(
            "retirement_expense_amount_monthly IS NULL OR "
            "(retirement_expense_amount_monthly >= 0 AND retirement_expense_amount_monthly <= 1000000000000)",
            name="ck_fp_plan_expense_amount",
        ),
        CheckConstraint(
            "target_monthly_income IS NULL OR "
            "(target_monthly_income >= 0 AND target_monthly_income <= 1000000000000)",
            name="ck_fp_plan_target_income",
        ),
    )

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    retirement_age: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    lifespan_age: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    inflation_rate: Mapped[Decimal] = mapped_column(
        Numeric(9, 6), nullable=False, server_default=text("0.030000")
    )
    default_return_rate: Mapped[Decimal] = mapped_column(
        Numeric(9, 6), nullable=False, server_default=text("0.050000")
    )
    current_living_expense_monthly: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default=text("0")
    )
    retirement_expense_mode: Mapped[str] = mapped_column(
        String(10), nullable=False, server_default=text("'ratio'")
    )
    retirement_expense_ratio: Mapped[Decimal] = mapped_column(
        Numeric(9, 6), nullable=False, server_default=text("0.700000")
    )
    retirement_expense_amount_monthly: Mapped[Decimal | None] = mapped_column(
        Numeric(19, 4), nullable=True
    )
    target_monthly_income: Mapped[Decimal | None] = mapped_column(Numeric(19, 4), nullable=True)
    tracking_set_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ft_tracking_set.id", ondelete="SET NULL"), nullable=True
    )
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
