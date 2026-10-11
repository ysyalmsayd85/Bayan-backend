"""Align legacy naive timestamp columns with the tz-aware ORM contract.

Every ``created_at``/``updated_at``/``added_date`` column in the schema is
declared ``DateTime(timezone=True)`` in the ORM layer except three legacy
tables that were provisioned without a timezone:

* ``book_ingestion_jobs.created_at`` / ``book_ingestion_jobs.updated_at``
* ``books.added_date``
* ``users.created_at`` / ``users.updated_at``

The ORM and runtime code always bind **aware UTC** datetimes
(``datetime.now(UTC)``); asyncpg rejects aware values bound to
``TIMESTAMP WITHOUT TIME ZONE`` columns ("can't subtract offset-naive and
offset-aware datetimes"), which:

* blocked the entire admin book-ingestion pipeline
  (``SqlalchemyIngestionJobRepo.save_batch`` erased every ingestion job with
  a 500), and
* silently disabled the admin-dashboard "New Users Today" / "Books Added
  Today" stats (``get_count_created_since`` / ``get_count_added_since``).

This migration promotes those five columns to ``TIMESTAMP WITH TIME ZONE``
(in-place reinterpretation of stored values as UTC, which is lossless —
all writers used UTC).  Each statement is introspection-guarded so it is a
no-op on a database already provisioned in the target shape.

Revision ID: 0056
Revises: 0055
Create Date: 2026-09-19
"""

from __future__ import annotations

import logging

import sqlalchemy as sa
from alembic import op

logger = logging.getLogger("alembic.migration.0056")

revision: str = "0056"
down_revision: str | None = "0055"
branch_labels: str | None = None
depends_on: str | None = None

_TARGETS: tuple[tuple[str, str], ...] = (
    ("book_ingestion_jobs", "created_at"),
    ("book_ingestion_jobs", "updated_at"),
    ("books", "added_date"),
    ("users", "created_at"),
    ("users", "updated_at"),
)


def _column_type(conn: sa.Connection, table: str, column: str) -> str | None:
    insp = sa.inspect(conn)
    if table not in set(insp.get_table_names()):
        return None
    for col in insp.get_columns(table):
        if col["name"] == column:
            return str(col["type"])
    return None


def upgrade() -> None:
    conn = op.get_bind()
    for table, column in _TARGETS:
        current = _column_type(conn, table, column)
        if current is None:
            logger.warning("[0056] %s.%s missing — skipping.", table, column)
            continue
        if "WITH TIME ZONE" in current:
            logger.info("[0056] %s.%s already tz-aware (%s) — no-op.", table, column, current)
            continue
        op.alter_column(
            table,
            column,
            type_=sa.dialects.postgresql.TIMESTAMP(timezone=True),
            existing_type=sa.DateTime(),
        )
        logger.info("[0056] Promoted %s.%s to TIMESTAMPTZ.", table, column)


def downgrade() -> None:
    conn = op.get_bind()
    for table, column in _TARGETS:
        current = _column_type(conn, table, column)
        if current is None or "WITH TIME ZONE" not in current:
            continue
        op.alter_column(
            table,
            column,
            type_=sa.DateTime(),
            existing_type=sa.dialects.postgresql.TIMESTAMP(timezone=True),
        )
        logger.info("[0056] Reverted %s.%s to naive timestamp.", table, column)
