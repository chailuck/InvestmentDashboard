from __future__ import annotations

from sqlalchemy import UniqueConstraint

from app.database.session import Base
from app.models.fp_base import FpExpenseFieldsMixin, FpIdentityMixin, expense_checks


class FpExpenseTemplate(FpIdentityMixin, FpExpenseFieldsMixin, Base):
    """`fp_expense_template` - the user-level future-expense library. Plans
    never reference a template live; they own snapshot copies
    (`fp_plan_expense`), so editing a template never changes a plan."""

    __tablename__ = "fp_expense_template"
    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_fp_expense_template_user_name"),
        *expense_checks("fp_expense_template"),
    )
