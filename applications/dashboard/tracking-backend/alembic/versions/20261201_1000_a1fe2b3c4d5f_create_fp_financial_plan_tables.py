r"""create_fp_financial_plan_tables

Revision ID: a1fe2b3c4d5f
Revises: c2d3e4f5a6b7
Create Date: 2026-12-01 10:00:00

ADR-028 - Personal Financial Plan module. ADDITIVE ONLY: creates the eight
``fp_*`` tables and touches no existing table (``ft_*`` rows are only the
targets of nullable SET NULL / CASCADE foreign keys from the new tables).

Upgrade order (dependency order):
  1. fp_user_profile
  2. fp_expense_template
  3. fp_plan                      (FK ft_tracking_set, SET NULL)
  4. fp_plan_item_type_rule       (FK fp_plan CASCADE, ft_item_type CASCADE)
  5. fp_plan_item                 (FK fp_plan CASCADE, ft_tracking_item/ft_item_type SET NULL)
  6. fp_plan_income_stream        (FK fp_plan CASCADE)
  7. fp_plan_expense              (FK fp_plan CASCADE, fp_expense_template SET NULL)
  8. fp_scenario                  (FK fp_plan CASCADE)

No data seeding. Requires the ``uuid-ossp`` extension (already present - every
``ft_*`` table uses ``uuid_generate_v4()``).

Downgrade is GUARDED: it drops the eight tables in reverse dependency order
(scenario, expense, income stream, item, type rule, plan, template, profile),
which permanently discards all financial-plan data. It therefore logs the row
count of every table and REFUSES to run when any fp_ table holds rows unless
the environment variable ``ALLOW_FP_DOWNGRADE_DATA_LOSS`` is set to a truthy
value (1/true/yes). An empty schema downgrades without the flag.
"""
from __future__ import annotations

import logging
import os
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "a1fe2b3c4d5f"
down_revision: Union[str, None] = "c2d3e4f5a6b7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_log = logging.getLogger("alembic.runtime.migration")

_UUID_DEFAULT = sa.text("uuid_generate_v4()")
_NOW = sa.text("now()")

# Reverse dependency order - used by downgrade() and the data-loss guard.
_DROP_ORDER = (
    "fp_scenario",
    "fp_plan_expense",
    "fp_plan_income_stream",
    "fp_plan_item",
    "fp_plan_item_type_rule",
    "fp_plan",
    "fp_expense_template",
    "fp_user_profile",
)

_CATEGORIES = "'education', 'housing', 'health', 'travel', 'family', 'vehicle', 'other'"
_FREQUENCIES = "'monthly', 'quarterly', 'annual', 'every_n_years'"


def _identity_columns() -> list[sa.Column]:
    return [
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=_UUID_DEFAULT, nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_NOW, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=_NOW, nullable=False),
    ]


def _expense_columns() -> list[sa.Column]:
    return [
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("category", sa.String(length=50), server_default=sa.text("'other'"), nullable=False),
        sa.Column("amount", sa.Numeric(19, 4), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("start_year", sa.SmallInteger(), nullable=False),
        sa.Column("end_year", sa.SmallInteger(), nullable=True),
        sa.Column("frequency", sa.String(length=16), nullable=True),
        sa.Column("interval_years", sa.SmallInteger(), nullable=True),
        sa.Column("real_growth_rate", sa.Numeric(9, 6), server_default=sa.text("0"), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
    ]


def _expense_checks(prefix: str) -> list[sa.CheckConstraint]:
    return [
        sa.CheckConstraint(f"category IN ({_CATEGORIES})", name=f"ck_{prefix}_category"),
        sa.CheckConstraint("amount >= 0 AND amount <= 1000000000000", name=f"ck_{prefix}_amount"),
        sa.CheckConstraint("kind IN ('one_time', 'recurring')", name=f"ck_{prefix}_kind"),
        sa.CheckConstraint("start_year >= 1900 AND start_year <= 2200", name=f"ck_{prefix}_start_year"),
        sa.CheckConstraint(
            "(kind = 'one_time' AND end_year IS NULL) OR "
            "(kind = 'recurring' AND end_year IS NOT NULL AND end_year >= start_year)",
            name=f"ck_{prefix}_end_year",
        ),
        sa.CheckConstraint(
            "(kind = 'one_time' AND frequency IS NULL) OR "
            f"(kind = 'recurring' AND frequency IN ({_FREQUENCIES}))",
            name=f"ck_{prefix}_frequency",
        ),
        sa.CheckConstraint(
            "(frequency = 'every_n_years' AND interval_years >= 2 AND interval_years <= 50) OR "
            "(COALESCE(frequency, '') <> 'every_n_years' AND interval_years IS NULL)",
            name=f"ck_{prefix}_interval_years",
        ),
        sa.CheckConstraint(
            "real_growth_rate >= -0.5 AND real_growth_rate <= 0.5",
            name=f"ck_{prefix}_real_growth_rate",
        ),
    ]


def upgrade() -> None:
    # 1. fp_user_profile ----------------------------------------------------
    op.create_table(
        "fp_user_profile",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_NOW, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=_NOW, nullable=False),
        sa.PrimaryKeyConstraint("user_id", name="pk_fp_user_profile"),
        sa.CheckConstraint(
            "date_of_birth IS NULL OR date_of_birth >= DATE '1900-01-01'",
            name="ck_fp_user_profile_dob_min",
        ),
    )

    # 2. fp_expense_template ------------------------------------------------
    op.create_table(
        "fp_expense_template",
        *_identity_columns(),
        *_expense_columns(),
        sa.PrimaryKeyConstraint("id", name="pk_fp_expense_template"),
        sa.UniqueConstraint("user_id", "name", name="uq_fp_expense_template_user_name"),
        *_expense_checks("fp_expense_template"),
    )
    op.create_index("ix_fp_expense_template_user_id", "fp_expense_template", ["user_id"])

    # 3. fp_plan ------------------------------------------------------------
    op.create_table(
        "fp_plan",
        *_identity_columns(),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("retirement_age", sa.SmallInteger(), nullable=False),
        sa.Column("lifespan_age", sa.SmallInteger(), nullable=False),
        sa.Column("inflation_rate", sa.Numeric(9, 6), server_default=sa.text("0.030000"), nullable=False),
        sa.Column("default_return_rate", sa.Numeric(9, 6), server_default=sa.text("0.050000"), nullable=False),
        sa.Column(
            "current_living_expense_monthly", sa.Numeric(19, 4), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("retirement_expense_mode", sa.String(length=10), server_default=sa.text("'ratio'"), nullable=False),
        sa.Column(
            "retirement_expense_ratio", sa.Numeric(9, 6), server_default=sa.text("0.700000"), nullable=False
        ),
        sa.Column("retirement_expense_amount_monthly", sa.Numeric(19, 4), nullable=True),
        sa.Column("target_monthly_income", sa.Numeric(19, 4), nullable=True),
        sa.Column("tracking_set_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_fp_plan"),
        sa.ForeignKeyConstraint(
            ["tracking_set_id"], ["ft_tracking_set.id"], name="fk_fp_plan_tracking_set_id", ondelete="SET NULL"
        ),
        sa.UniqueConstraint("user_id", "name", name="uq_fp_plan_user_name"),
        sa.CheckConstraint("retirement_age >= 18 AND retirement_age <= 100", name="ck_fp_plan_retirement_age"),
        sa.CheckConstraint("lifespan_age >= 30 AND lifespan_age <= 120", name="ck_fp_plan_lifespan_age"),
        sa.CheckConstraint("lifespan_age > retirement_age", name="ck_fp_plan_lifespan_gt_retirement"),
        sa.CheckConstraint("inflation_rate >= -0.05 AND inflation_rate <= 0.30", name="ck_fp_plan_inflation"),
        sa.CheckConstraint(
            "default_return_rate >= -0.5 AND default_return_rate <= 1.0", name="ck_fp_plan_default_return"
        ),
        sa.CheckConstraint(
            "current_living_expense_monthly >= 0 AND current_living_expense_monthly <= 1000000000000",
            name="ck_fp_plan_living_expense",
        ),
        sa.CheckConstraint("retirement_expense_mode IN ('ratio', 'amount')", name="ck_fp_plan_expense_mode"),
        sa.CheckConstraint(
            "retirement_expense_ratio >= 0 AND retirement_expense_ratio <= 5", name="ck_fp_plan_expense_ratio"
        ),
        sa.CheckConstraint(
            "retirement_expense_amount_monthly IS NULL OR "
            "(retirement_expense_amount_monthly >= 0 AND retirement_expense_amount_monthly <= 1000000000000)",
            name="ck_fp_plan_expense_amount",
        ),
        sa.CheckConstraint(
            "target_monthly_income IS NULL OR "
            "(target_monthly_income >= 0 AND target_monthly_income <= 1000000000000)",
            name="ck_fp_plan_target_income",
        ),
    )
    op.create_index("ix_fp_plan_user_id", "fp_plan", ["user_id"])

    # 4. fp_plan_item_type_rule --------------------------------------------
    op.create_table(
        "fp_plan_item_type_rule",
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("item_type_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("included", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("plan_id", "item_type_id", name="pk_fp_plan_item_type_rule"),
        sa.ForeignKeyConstraint(
            ["plan_id"], ["fp_plan.id"], name="fk_fp_plan_item_type_rule_plan_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["item_type_id"],
            ["ft_item_type.id"],
            name="fk_fp_plan_item_type_rule_item_type_id",
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_fp_plan_item_type_rule_user_id", "fp_plan_item_type_rule", ["user_id"])

    # 5. fp_plan_item -------------------------------------------------------
    op.create_table(
        "fp_plan_item",
        *_identity_columns(),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("source", sa.String(length=10), nullable=False),
        sa.Column("tracking_item_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("item_type_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("amount", sa.Numeric(19, 4), server_default=sa.text("0"), nullable=False),
        sa.Column("is_frozen", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("frozen_as_of", sa.String(length=7), nullable=True),
        sa.Column("live_cache_amount", sa.Numeric(19, 4), nullable=True),
        sa.Column("live_cache_as_of", sa.String(length=7), nullable=True),
        sa.Column("return_rate", sa.Numeric(9, 6), nullable=True),
        sa.Column("interest_rate", sa.Numeric(9, 6), nullable=True),
        sa.Column("monthly_payment", sa.Numeric(19, 4), nullable=True),
        sa.Column("remaining_term_months", sa.SmallInteger(), nullable=True),
        sa.Column("is_liquid", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("withdrawal_priority", sa.SmallInteger(), server_default=sa.text("100"), nullable=False),
        sa.Column("include_override", sa.Boolean(), nullable=True),
        sa.Column("order_index", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_fp_plan_item"),
        sa.ForeignKeyConstraint(["plan_id"], ["fp_plan.id"], name="fk_fp_plan_item_plan_id", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["tracking_item_id"],
            ["ft_tracking_item.id"],
            name="fk_fp_plan_item_tracking_item_id",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["item_type_id"], ["ft_item_type.id"], name="fk_fp_plan_item_item_type_id", ondelete="SET NULL"
        ),
        sa.CheckConstraint("kind IN ('asset', 'liability')", name="ck_fp_plan_item_kind"),
        sa.CheckConstraint("source IN ('manual', 'tracking')", name="ck_fp_plan_item_source"),
        sa.CheckConstraint("amount >= 0 AND amount <= 1000000000000", name="ck_fp_plan_item_amount"),
        sa.CheckConstraint(
            "source = 'tracking' OR is_frozen = false", name="ck_fp_plan_item_frozen_tracking_only"
        ),
        sa.CheckConstraint(
            "return_rate IS NULL OR (return_rate >= -0.5 AND return_rate <= 1.0)",
            name="ck_fp_plan_item_return_rate",
        ),
        sa.CheckConstraint(
            "interest_rate IS NULL OR (interest_rate >= 0 AND interest_rate <= 1)",
            name="ck_fp_plan_item_interest_rate",
        ),
        sa.CheckConstraint(
            "monthly_payment IS NULL OR (monthly_payment >= 0 AND monthly_payment <= 1000000000000)",
            name="ck_fp_plan_item_monthly_payment",
        ),
        sa.CheckConstraint(
            "remaining_term_months IS NULL OR (remaining_term_months >= 1 AND remaining_term_months <= 1200)",
            name="ck_fp_plan_item_remaining_term",
        ),
        sa.CheckConstraint(
            "(kind = 'asset' AND interest_rate IS NULL AND monthly_payment IS NULL "
            "AND remaining_term_months IS NULL) OR (kind = 'liability' AND return_rate IS NULL)",
            name="ck_fp_plan_item_rate_by_kind",
        ),
    )
    op.create_index("ix_fp_plan_item_user_id", "fp_plan_item", ["user_id"])
    op.create_index("ix_fp_plan_item_plan", "fp_plan_item", ["plan_id", "order_index"])
    op.create_index(
        "uq_fp_plan_item_plan_tracking",
        "fp_plan_item",
        ["plan_id", "tracking_item_id"],
        unique=True,
        postgresql_where=sa.text("tracking_item_id IS NOT NULL"),
    )

    # 6. fp_plan_income_stream ---------------------------------------------
    op.create_table(
        "fp_plan_income_stream",
        *_identity_columns(),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("amount_monthly", sa.Numeric(19, 4), nullable=False),
        sa.Column("start_age", sa.SmallInteger(), nullable=True),
        sa.Column("end_mode", sa.String(length=12), server_default=sa.text("'retirement'"), nullable=False),
        sa.Column("end_age", sa.SmallInteger(), nullable=True),
        sa.Column("real_growth_rate", sa.Numeric(9, 6), server_default=sa.text("0"), nullable=False),
        sa.Column("order_index", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_fp_plan_income_stream"),
        sa.ForeignKeyConstraint(
            ["plan_id"], ["fp_plan.id"], name="fk_fp_plan_income_stream_plan_id", ondelete="CASCADE"
        ),
        sa.CheckConstraint(
            "amount_monthly >= 0 AND amount_monthly <= 1000000000000", name="ck_fp_plan_income_amount"
        ),
        sa.CheckConstraint(
            "start_age IS NULL OR (start_age >= 0 AND start_age <= 120)", name="ck_fp_plan_income_start_age"
        ),
        sa.CheckConstraint("end_mode IN ('retirement', 'age', 'lifespan')", name="ck_fp_plan_income_end_mode"),
        sa.CheckConstraint(
            "(end_mode = 'age' AND end_age IS NOT NULL AND end_age >= 0 AND end_age <= 120 "
            "AND (start_age IS NULL OR end_age > start_age)) OR (end_mode <> 'age' AND end_age IS NULL)",
            name="ck_fp_plan_income_end_age",
        ),
        sa.CheckConstraint(
            "real_growth_rate >= -0.5 AND real_growth_rate <= 0.5", name="ck_fp_plan_income_growth"
        ),
    )
    op.create_index("ix_fp_plan_income_stream_user_id", "fp_plan_income_stream", ["user_id"])
    op.create_index("ix_fp_plan_income_stream_plan", "fp_plan_income_stream", ["plan_id", "order_index"])

    # 7. fp_plan_expense ----------------------------------------------------
    op.create_table(
        "fp_plan_expense",
        *_identity_columns(),
        *_expense_columns(),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_expense_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_fp_plan_expense"),
        sa.ForeignKeyConstraint(["plan_id"], ["fp_plan.id"], name="fk_fp_plan_expense_plan_id", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["source_expense_id"],
            ["fp_expense_template.id"],
            name="fk_fp_plan_expense_source_expense_id",
            ondelete="SET NULL",
        ),
        *_expense_checks("fp_plan_expense"),
    )
    op.create_index("ix_fp_plan_expense_user_id", "fp_plan_expense", ["user_id"])
    op.create_index("ix_fp_plan_expense_plan", "fp_plan_expense", ["plan_id"])
    op.create_index(
        "uq_fp_plan_expense_plan_source",
        "fp_plan_expense",
        ["plan_id", "source_expense_id"],
        unique=True,
        postgresql_where=sa.text("source_expense_id IS NOT NULL"),
    )

    # 8. fp_scenario --------------------------------------------------------
    op.create_table(
        "fp_scenario",
        *_identity_columns(),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "overrides", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name="pk_fp_scenario"),
        sa.ForeignKeyConstraint(["plan_id"], ["fp_plan.id"], name="fk_fp_scenario_plan_id", ondelete="CASCADE"),
        sa.UniqueConstraint("plan_id", "name", name="uq_fp_scenario_plan_name"),
        sa.CheckConstraint("jsonb_typeof(overrides) = 'object'", name="ck_fp_scenario_overrides_object"),
    )
    op.create_index("ix_fp_scenario_user_id", "fp_scenario", ["user_id"])
    op.create_index("ix_fp_scenario_plan", "fp_scenario", ["plan_id"])


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


def downgrade() -> None:
    bind = op.get_bind()

    # GUARD - the drop below discards every financial plan permanently.
    counts: dict[str, int] = {}
    for table in _DROP_ORDER:
        counts[table] = int(bind.execute(sa.text(f"SELECT count(*) FROM {table}")).scalar_one())
    _log.warning("fp_* row counts before downgrade: %s", counts)

    total = sum(counts.values())
    if total and not _truthy(os.environ.get("ALLOW_FP_DOWNGRADE_DATA_LOSS")):
        raise RuntimeError(
            f"Cannot downgrade {revision}: fp_* tables hold {total} row(s) {counts}; the downgrade "
            "would permanently delete all financial-plan data. Take a backup and re-run with "
            "ALLOW_FP_DOWNGRADE_DATA_LOSS=true to proceed."
        )

    for table in _DROP_ORDER:
        op.drop_table(table)
