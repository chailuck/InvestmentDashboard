from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base
from app.models.fp_base import FpIdentityMixin


class FpScenario(FpIdentityMixin, Base):
    """`fp_scenario` - a named, partial override set (JSONB, schemaVersion 1)
    stored per plan and applied to an in-memory copy of the engine input.
    Projection results are never stored."""

    __tablename__ = "fp_scenario"
    __table_args__ = (
        UniqueConstraint("plan_id", "name", name="uq_fp_scenario_plan_name"),
        Index("ix_fp_scenario_plan", "plan_id"),
        CheckConstraint("jsonb_typeof(overrides) = 'object'", name="ck_fp_scenario_overrides_object"),
    )

    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("fp_plan.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    overrides: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
