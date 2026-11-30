from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base
from app.models.fp_base import FpIdentityMixin


class FpPlanItem(FpIdentityMixin, Base):
    """`fp_plan_item` - an asset or liability inside ONE plan. ``source =
    'tracking'`` rows hold a nullable pointer (ON DELETE SET NULL) to an
    `ft_tracking_item`; a NULL pointer on a tracking row means "link broken"
    (derived state - the cached value is used). The ft_* rows are read-only
    to this module."""

    __tablename__ = "fp_plan_item"
    __table_args__ = (
        Index("ix_fp_plan_item_plan", "plan_id", "order_index"),
        Index(
            "uq_fp_plan_item_plan_tracking",
            "plan_id",
            "tracking_item_id",
            unique=True,
            postgresql_where=text("tracking_item_id IS NOT NULL"),
        ),
        CheckConstraint("kind IN ('asset', 'liability')", name="ck_fp_plan_item_kind"),
        CheckConstraint("source IN ('manual', 'tracking')", name="ck_fp_plan_item_source"),
        CheckConstraint("amount >= 0 AND amount <= 1000000000000", name="ck_fp_plan_item_amount"),
        CheckConstraint(
            "source = 'tracking' OR is_frozen = false", name="ck_fp_plan_item_frozen_tracking_only"
        ),
        CheckConstraint(
            "return_rate IS NULL OR (return_rate >= -0.5 AND return_rate <= 1.0)",
            name="ck_fp_plan_item_return_rate",
        ),
        CheckConstraint(
            "interest_rate IS NULL OR (interest_rate >= 0 AND interest_rate <= 1)",
            name="ck_fp_plan_item_interest_rate",
        ),
        CheckConstraint(
            "monthly_payment IS NULL OR (monthly_payment >= 0 AND monthly_payment <= 1000000000000)",
            name="ck_fp_plan_item_monthly_payment",
        ),
        CheckConstraint(
            "remaining_term_months IS NULL OR (remaining_term_months >= 1 AND remaining_term_months <= 1200)",
            name="ck_fp_plan_item_remaining_term",
        ),
        CheckConstraint(
            "(kind = 'asset' AND interest_rate IS NULL AND monthly_payment IS NULL "
            "AND remaining_term_months IS NULL) OR (kind = 'liability' AND return_rate IS NULL)",
            name="ck_fp_plan_item_rate_by_kind",
        ),
    )

    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("fp_plan.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    source: Mapped[str] = mapped_column(String(10), nullable=False)
    tracking_item_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ft_tracking_item.id", ondelete="SET NULL"), nullable=True
    )
    item_type_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ft_item_type.id", ondelete="SET NULL"), nullable=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default=text("0"))
    is_frozen: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    frozen_as_of: Mapped[str | None] = mapped_column(String(7), nullable=True)
    live_cache_amount: Mapped[Decimal | None] = mapped_column(Numeric(19, 4), nullable=True)
    live_cache_as_of: Mapped[str | None] = mapped_column(String(7), nullable=True)
    return_rate: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    interest_rate: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    monthly_payment: Mapped[Decimal | None] = mapped_column(Numeric(19, 4), nullable=True)
    remaining_term_months: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    is_liquid: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    withdrawal_priority: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text("100")
    )
    include_override: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    order_index: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
