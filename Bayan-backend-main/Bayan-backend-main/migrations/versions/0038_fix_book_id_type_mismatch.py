"""Fix book_id type mismatch — change VARCHAR(36) to INTEGER with FK to books.id.

Tables affected:
  - saved_books
  - collection_books
  - recently_viewed
  - reviews
  - reader_bookmarks
  - reader_notes
  - book_contents

All get book_id changed from VARCHAR(36) to INTEGER with a foreign key
to books.id ON DELETE CASCADE.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

logger = logging.getLogger("alembic.migration.0038")

revision: str = "0038"
down_revision: str | None = "0037"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES: list[dict[str, str]] = [
    {"name": "saved_books", "fk_name": "fk_saved_books_book_id"},
    {"name": "collection_books", "fk_name": "fk_collection_books_book_id"},
    {"name": "recently_viewed", "fk_name": "fk_recently_viewed_book_id"},
    {"name": "reviews", "fk_name": "fk_reviews_book_id"},
    {"name": "reader_bookmarks", "fk_name": "fk_reader_bookmarks_book_id"},
    {"name": "reader_notes", "fk_name": "fk_reader_notes_book_id"},
    {"name": "book_contents", "fk_name": "fk_book_contents_book_id"},
]


def _column_is_integer(conn: sa.Connection, table: str, column: str) -> bool:
    """Return True if *column* on *table* is already an INTEGER type."""
    try:
        cols = {c["name"]: c["type"] for c in inspect(conn).get_columns(table)}
    except Exception:
        # Table may not exist yet (legacy tables created by 0033) — treat as
        # "not an integer" so the caller attempts the alter and fails loudly.
        return False
    col_type = cols.get(column)
    if col_type is None:
        return False
    return str(col_type).lower() in ("integer", "int", "bigint", "smallint", "int4", "int8", "int2")


def _fk_exists(conn: sa.Connection, table: str, fk_name: str) -> bool:
    """Return True if the named foreign-key constraint exists on *table*."""
    try:
        existing = {fk["name"] for fk in inspect(conn).get_foreign_keys(table)}
    except Exception:
        return False
    return fk_name in existing


def upgrade() -> None:
    conn = op.get_bind()

    for tbl in _TABLES:
        table = tbl["name"]
        fk_name = tbl["fk_name"]

        # Idempotent: only alter when the column is not already integer.
        if not _column_is_integer(conn, table, "book_id"):
            with op.batch_alter_table(table) as batch_op:
                batch_op.alter_column(
                    "book_id",
                    type_=sa.Integer(),
                    postgresql_using="book_id::integer",
                )
            logger.info("Altered book_id to INTEGER in %s", table)

        # Idempotent: only add the FK when it does not already exist.
        if not _fk_exists(conn, table, fk_name):
            with op.batch_alter_table(table) as batch_op:
                batch_op.create_foreign_key(
                    fk_name,
                    "books",
                    ["book_id"],
                    ["id"],
                    ondelete="CASCADE",
                )
            logger.info("Added FK constraint %s on %s", fk_name, table)
        else:
            logger.info("FK constraint %s already present on %s", fk_name, table)


def downgrade() -> None:
    conn = op.get_bind()

    for tbl in _TABLES:
        table = tbl["name"]
        fk_name = tbl["fk_name"]

        if _fk_exists(conn, table, fk_name):
            with op.batch_alter_table(table) as batch_op:
                batch_op.drop_constraint(fk_name, type_="foreignkey")
            logger.info("Dropped FK constraint %s from %s", fk_name, table)

        # Idempotent: only revert when the column is currently integer.
        if _column_is_integer(conn, table, "book_id"):
            with op.batch_alter_table(table) as batch_op:
                batch_op.alter_column(
                    "book_id",
                    type_=sa.String(36),
                    postgresql_using="book_id::varchar(36)",
                )
            logger.info("Reverted book_id to VARCHAR(36) in %s", table)
