from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base


class FpUserProfile(Base):
    """`fp_user_profile` - one row per user (opaque ``user_id`` pk). Holds the
    date of birth (PII - never logged, only returned to its owner). The
    "not in the future" / "age <= 110" rules live in the service layer (a
    CHECK on CURRENT_DATE is non-immutable and breaks restore)."""

    __tablename__ = "fp_user_profile"
    __table_args__ = (
        CheckConstraint(
            "date_of_birth IS NULL OR date_of_birth >= DATE '1900-01-01'",
            name="ck_fp_user_profile_dob_min",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
