"""Alembic migration test for ``a1fe2b3c4d5f`` (financial-plan tables, ADR-028).

Runs the REAL migration chain against the DEDICATED throwaway database
``investment_migration_test_db`` - NEVER ``investment_db`` /
``investment_test_db`` (same guard + subprocess approach as
``test_item_type_migration.py``: alembic's env.py uses ``asyncio.run`` which
must not run inside pytest-asyncio's loop).

Asserts: upgrade creates the eight fp_* tables with every column the ORM
models declare; the migration is additive (ft_* tables untouched); the guarded
downgrade refuses to drop populated tables unless
``ALLOW_FP_DOWNGRADE_DATA_LOSS`` is set, and drops an empty schema cleanly.
"""

from __future__ import annotations

import os
import subprocess
import sys
import uuid

import pytest
import sqlalchemy as sa

from app.database.session import Base

MIGRATION_TEST_DB = "investment_migration_test_db"
_HOST = os.environ.get("MIGRATION_TEST_DB_HOST", "postgres")
_SYNC_URL = f"postgresql+psycopg2://postgres:postgres@{_HOST}:5432/{MIGRATION_TEST_DB}"
_ASYNC_URL = f"postgresql+asyncpg://postgres:postgres@{_HOST}:5432/{MIGRATION_TEST_DB}"
_APP_DIR = "/app"

PARENT = "c2d3e4f5a6b7"
TARGET = "a1fe2b3c4d5f"

if "migration_test" not in MIGRATION_TEST_DB:  # HARD GUARD - this suite DROPs tables
    raise RuntimeError(f"Refusing to run migration tests against {MIGRATION_TEST_DB!r}")

FP_TABLES = (
    "fp_user_profile",
    "fp_expense_template",
    "fp_plan",
    "fp_plan_item_type_rule",
    "fp_plan_item",
    "fp_plan_income_stream",
    "fp_plan_expense",
    "fp_scenario",
)
_DROP_ALL = (
    ", ".join(FP_TABLES)
    + ", ft_item_type_capability, ft_bond, ft_initial_investment_entry, "
    "ft_update_tracking_list_balance, ft_update_tracking_list, ft_tracking_item, "
    "ft_sub_category, ft_category, ft_tracking_set, ft_item_type, ft_alembic_version"
)


def _alembic(*args: str, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["DATABASE_URL"] = _ASYNC_URL
    env.pop("ALLOW_FP_DOWNGRADE_DATA_LOSS", None)
    env.update(extra_env or {})
    return subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "alembic.ini", *args],
        cwd=_APP_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )


def _ok(*args: str, extra_env: dict[str, str] | None = None) -> None:
    proc = _alembic(*args, extra_env=extra_env)
    assert proc.returncode == 0, f"alembic {args} failed:\nSTDOUT{proc.stdout}\nSTDERR{proc.stderr}"


@pytest.fixture
def migration_engine():
    assert "migration_test" in _SYNC_URL
    eng = sa.create_engine(_SYNC_URL, future=True)

    def wipe():
        with eng.begin() as c:
            c.execute(sa.text('CREATE EXTENSION IF NOT EXISTS "uuid-ossp"'))
            c.execute(sa.text(f"DROP TABLE IF EXISTS {_DROP_ALL} CASCADE"))
            c.execute(sa.text("DROP FUNCTION IF EXISTS ft_tracking_item_sync_type_fn() CASCADE"))

    wipe()
    try:
        yield eng
    finally:
        wipe()
        eng.dispose()


def _tables(eng) -> set[str]:
    return set(sa.inspect(eng).get_table_names())


def test_there_is_a_single_head_and_it_is_ours():
    proc = _alembic("heads")
    assert proc.returncode == 0, proc.stderr
    heads = [line.split()[0] for line in proc.stdout.splitlines() if line.strip()]
    assert heads == [TARGET]


def test_upgrade_creates_all_tables_matching_the_orm_models(migration_engine):
    eng = migration_engine
    _ok("upgrade", PARENT)
    before = _tables(eng)
    assert not set(FP_TABLES) & before

    _ok("upgrade", TARGET)
    insp = sa.inspect(eng)
    assert set(FP_TABLES) <= _tables(eng)
    assert before <= _tables(eng)  # additive: nothing else was dropped

    for name in FP_TABLES:
        migrated = {c["name"] for c in insp.get_columns(name)}
        declared = {c.name for c in Base.metadata.tables[name].columns}
        assert migrated == declared, (name, migrated ^ declared)
        migrated_checks = {c["name"] for c in insp.get_check_constraints(name)}
        declared_checks = {c.name for c in Base.metadata.tables[name].constraints if isinstance(c, sa.CheckConstraint)}
        assert migrated_checks == declared_checks, (name, migrated_checks ^ declared_checks)

    plan_item_indexes = {i["name"] for i in insp.get_indexes("fp_plan_item")}
    assert {"ix_fp_plan_item_plan", "uq_fp_plan_item_plan_tracking", "ix_fp_plan_item_user_id"} <= plan_item_indexes
    assert "uq_fp_plan_expense_plan_source" in {i["name"] for i in insp.get_indexes("fp_plan_expense")}
    uniques = {u["name"] for u in insp.get_unique_constraints("fp_plan")}
    assert "uq_fp_plan_user_name" in uniques

    # ON DELETE rules from the design
    fks = {fk["name"]: fk["options"].get("ondelete") for t in FP_TABLES for fk in insp.get_foreign_keys(t)}
    assert fks["fk_fp_plan_item_tracking_item_id"] == "SET NULL"
    assert fks["fk_fp_plan_item_item_type_id"] == "SET NULL"
    assert fks["fk_fp_plan_expense_source_expense_id"] == "SET NULL"
    assert fks["fk_fp_plan_tracking_set_id"] == "SET NULL"
    assert fks["fk_fp_plan_item_plan_id"] == "CASCADE"
    assert fks["fk_fp_scenario_plan_id"] == "CASCADE"
    assert fks["fk_fp_plan_item_type_rule_item_type_id"] == "CASCADE"


def test_constraints_are_enforced_by_the_migrated_schema(migration_engine):
    eng = migration_engine
    _ok("upgrade", TARGET)
    uid = uuid.uuid4()
    with eng.begin() as c:
        c.execute(
            sa.text("INSERT INTO fp_plan (user_id, name, retirement_age, lifespan_age) VALUES (:u, 'ok', 60, 90)"),
            {"u": uid},
        )
    for sql in (
        "INSERT INTO fp_plan (user_id, name, retirement_age, lifespan_age) VALUES (:u, 'ok', 60, 90)",  # unique
        "INSERT INTO fp_plan (user_id, name, retirement_age, lifespan_age) VALUES (:u, 'x', 60, 60)",  # lifespan > retirement
        "INSERT INTO fp_user_profile (user_id, date_of_birth) VALUES (:u, DATE '1800-01-01')",
    ):
        with pytest.raises(sa.exc.IntegrityError):
            with eng.begin() as c:
                c.execute(sa.text(sql), {"u": uid})


def test_downgrade_of_an_empty_schema_drops_everything_and_reupgrade_works(migration_engine):
    eng = migration_engine
    _ok("upgrade", TARGET)
    _ok("downgrade", PARENT)
    assert not set(FP_TABLES) & _tables(eng)
    assert "ft_tracking_set" in _tables(eng)  # ft_* untouched
    _ok("upgrade", TARGET)
    assert set(FP_TABLES) <= _tables(eng)


def test_downgrade_with_data_is_refused_unless_explicitly_allowed(migration_engine):
    eng = migration_engine
    _ok("upgrade", TARGET)
    with eng.begin() as c:
        c.execute(sa.text("INSERT INTO fp_user_profile (user_id) VALUES (:u)"), {"u": uuid.uuid4()})

    refused = _alembic("downgrade", PARENT)
    assert refused.returncode != 0
    assert "ALLOW_FP_DOWNGRADE_DATA_LOSS" in refused.stderr + refused.stdout
    assert set(FP_TABLES) <= _tables(eng)  # nothing was dropped
    with eng.connect() as c:
        assert c.execute(sa.text("SELECT count(*) FROM fp_user_profile")).scalar_one() == 1

    forced = _alembic("downgrade", PARENT, extra_env={"ALLOW_FP_DOWNGRADE_DATA_LOSS": "true"})
    assert forced.returncode == 0, forced.stderr
    assert not set(FP_TABLES) & _tables(eng)
