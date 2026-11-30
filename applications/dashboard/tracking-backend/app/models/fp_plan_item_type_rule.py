from __future__ import annotations

import uuid

from sqlalchemy import Boolean, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base


class FpPlanItemTypeRule(Base):
    """`fp_plan_item_type_rule` - per-plan include/exclude rule for an
    `ft_item_type`. Seeded on plan creation (Property excluded, driven by the
    ``counts_as_property`` capability - never by label). A type with no row is
    treated as included."""

    __tablename__ = "fp_plan_item_type_rule"

    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("fp_plan.id", ondelete="CASCADE"), primary_key=True
    )
    item_type_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ft_item_type.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    included: Mapped[bool] = mapped_column(Boolean, nullable=False)
