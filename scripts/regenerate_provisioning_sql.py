"""Regenerate ``neon_database.sql`` from the canonical ORM metadata.

THIS FILE IS GENERATED — do not hand-edit it.  Any schema change must ship
as an Alembic migration first, then this script is re-run.

Why this path: ``alembic upgrade head --sql`` (Alembic offline mode) cannot
render this history because several migrations introspect the live database
(``sa.inspect(op.get_bind())``) at upgrade time, which is undefined in
offline mode.  The ORM metadata that Alembic targets (``Base.metadata``) is
the same source of truth, so compiling ``CREATE TABLE``/``CREATE INDEX`` from
it produces an equivalent, deterministic provisioning script for fresh
environments (Neon, local Postgres, etc.).

Usage::

    python scripts/regenerate_provisioning_sql.py > neon_database.sql
"""

from __future__ import annotations

import pkgutil
import sys
from pathlib import Path

from sqlalchemy import MetaData, create_mock_engine


def _load_all_models() -> MetaData:
    """Import every model module so its tables register on Base.metadata."""
    import infrastructure.database as db_pkg
    from infrastructure.database import models as _models
    from infrastructure.database import models as base_module_holder  # noqa: F401

    for mod in list(pkgutil.iter_modules(db_pkg.__path__)):
        __import__(f"infrastructure.database.{mod.name}")

    return _models.Base.metadata


def _render_schema(metadata: MetaData) -> str:
    from sqlalchemy.schema import CreateIndex, CreateTable

    lines: list[str] = []
    lines.append("-- ─────────────────────────────────────────────────────────────────────────")
    lines.append("-- Bayan — canonical provisioning schema (GENERATED)")
    lines.append("-- Source: infrastructure/database ORM metadata (Base.metadata), target Postgres")
    lines.append(
        "-- Do NOT hand-edit.  Change schema via Alembic migrations, then run scripts/regenerate_provisioning_sql.py."
    )
    lines.append(f"-- Generated: tables={len(metadata.tables)}")
    lines.append("-- ─────────────────────────────────────────────────────────────────────────")
    lines.append("")

    engine = create_mock_engine("postgresql://", executor=lambda sql, *a, **k: None)
    dialect = engine.dialect

    for table in metadata.sorted_tables:
        compiled = str(CreateTable(table).compile(dialect=dialect)).strip()
        lines.append(compiled.replace("CREATE TABLE ", "CREATE TABLE IF NOT EXISTS ", 1) + ";")
        for index in sorted(table.indexes, key=lambda i: i.name or ""):
            lines.append(str(CreateIndex(index).compile(dialect=dialect)).strip() + ";")
        lines.append("")

    return "\n".join(lines)


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(root))

    metadata = _load_all_models()
    rendered = _render_schema(metadata)
    target = root / "neon_database.sql"
    target.write_text(rendered, encoding="utf-8")
    print(f"Wrote {target} ({len(metadata.tables)} tables)")


if __name__ == "__main__":
    main()
