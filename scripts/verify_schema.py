"""Compare the live database schema with the ORM metadata.

Usage:
    MINI_SURVEY_DATABASE_URL=... python scripts/verify_schema.py

Exit code 0 when every table/column/index of the ORM exists in the database and
there is no unexpected table (except alembic_version).  Used after
`alembic upgrade head` so the migration and the models cannot drift apart.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import sqlalchemy as sa

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mini_survey.db import Base, build_engine  # noqa: E402
from mini_survey import models  # noqa: F401,E402

IGNORED_TABLES = {"alembic_version"}


def main() -> int:
    url = os.environ.get("MINI_SURVEY_DATABASE_URL")
    if not url:
        print("MINI_SURVEY_DATABASE_URL is not set", file=sys.stderr)
        return 2

    engine = build_engine(url)
    inspector = sa.inspect(engine)
    live_tables = set(inspector.get_table_names()) - IGNORED_TABLES
    model_tables = set(Base.metadata.tables)
    problems: list[str] = []

    for missing in sorted(model_tables - live_tables):
        problems.append("missing table: " + missing)
    for extra in sorted(live_tables - model_tables):
        problems.append("unexpected table: " + extra)

    for name in sorted(model_tables & live_tables):
        table = Base.metadata.tables[name]
        live_columns = {column["name"]: column for column in inspector.get_columns(name)}
        for column in table.columns:
            live = live_columns.get(column.name)
            if live is None:
                problems.append(f"{name}: missing column {column.name}")
                continue
            if bool(live["nullable"]) != bool(column.nullable):
                problems.append(
                    f"{name}.{column.name}: nullable live={live['nullable']} model={column.nullable}"
                )
        live_indexes = {index["name"] for index in inspector.get_indexes(name)}
        for index in table.indexes:
            if index.name not in live_indexes:
                problems.append(f"{name}: missing index {index.name}")
        for constraint in table.constraints:
            if isinstance(constraint, sa.UniqueConstraint) and constraint.name:
                live_uniques = {
                    item["name"] for item in inspector.get_unique_constraints(name)
                }
                if constraint.name not in live_indexes | live_uniques:
                    problems.append(f"{name}: missing unique constraint {constraint.name}")

    engine.dispose()

    print(f"tables: live={len(live_tables)} model={len(model_tables)}")
    for name in sorted(model_tables & live_tables):
        table = Base.metadata.tables[name]
        print(f"  {name}: {len(table.columns)} columns, {len(table.indexes)} indexes")
    if problems:
        print("SCHEMA MISMATCH", file=sys.stderr)
        for problem in problems:
            print("  - " + problem, file=sys.stderr)
        return 1
    print("RESULT: OK (migration matches the ORM models)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
