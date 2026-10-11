"""Dedicated Author entity (F3) — normalized ``authors`` table.

This migration:
1. Creates the ``authors`` table (id, name, name_normalized, bio, tenant_id,
   created_at) with a ``UNIQUE (tenant_id, name_normalized)`` constraint.
2. Adds ``books.author_id`` (INTEGER, nullable, FK → ``authors.id`` ON DELETE
   SET NULL) so per-book author references can be set going forward.
3. Backfills ``authors`` from existing distinct ``btrim(books.author)`` values
   (per tenant) and links ``books.author_id`` to them.

Notes
-----
- The existing ``books.author`` TEXT column is **retained** (denormalized copy
  used by search/FTS/legacy clients) — no data is dropped.
- Every statement is wrapped in a savepoint so a failure on one step is logged
  and skipped rather than aborting the whole migration.
- ``downgrade()`` drops the FK/index, the added column, and the ``authors``
  table.
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

logger = logging.getLogger("alembic.migration.0043")

revision: str = "0043"
down_revision: str | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_DEFAULT_TENANT = "00000000000000000000000000000000"


@contextlib.contextmanager
def _safe_step(conn: sa.Connection, label: str) -> object:
    """Run a body inside a SAVEPOINT so a failure never aborts the transaction."""
    try:
        with conn.begin_nested():
            yield
    except Exception as exc:
        logger.warning("Migration 0043: step '%s' failed and was skipped — %s", label, exc)


def upgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    tables = set(insp.get_table_names())

    # ── 1. Create the authors table ──────────────────────────────────────
    if "authors" not in tables:
        with _safe_step(conn, "create authors"):
            op.create_table(
                "authors",
                sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
                sa.Column("name", sa.Text(), nullable=False),
                sa.Column("name_normalized", sa.Text(), nullable=False),
                sa.Column("bio", sa.Text(), nullable=True),
                sa.Column(
                    "tenant_id",
                    sa.String(36),
                    nullable=False,
                    server_default=sa.text(f"'{_DEFAULT_TENANT}'"),
                ),
                sa.Column(
                    "created_at",
                    sa.DateTime(timezone=True),
                    nullable=False,
                    server_default=sa.func.now(),
                ),
                sa.UniqueConstraint("tenant_id", "name_normalized", name="uq_authors_tenant_name_normalized"),
            )
            logger.info("[0043] Created authors table.")

    # ── 2. Add books.author_id (FK → authors.id, ON DELETE SET NULL) ─────
    if "books" in tables:
        book_cols = {c["name"] for c in insp.get_columns("books")}
        if "author_id" not in book_cols:
            with _safe_step(conn, "add books.author_id"):
                op.add_column(
                    "books",
                    sa.Column(
                        "author_id",
                        sa.Integer(),
                        sa.ForeignKey("authors.id", ondelete="SET NULL", name="fk_books_author_id"),
                        nullable=True,
                    ),
                )
                logger.info("[0043] Added books.author_id FK column.")
        with _safe_step(conn, "index books.author_id"):
            op.create_index("ix_books_author_id", "books", ["author_id"])
            logger.info("[0043] Indexed books.author_id.")

    # ── 3. Backfill authors from distinct btrim(books.author) values ─────
    if "authors" in tables and "books" in tables:
        with _safe_step(conn, "backfill authors"):
            conn.execute(
                sa.text(
                    "INSERT INTO authors (name, name_normalized, tenant_id) "
                    "SELECT DISTINCT btrim(author), btrim(author), tenant_id "
                    "FROM books "
                    "WHERE btrim(author) IS NOT NULL AND btrim(author) <> '' "
                    "ON CONFLICT (tenant_id, name_normalized) DO NOTHING"
                )
            )
            logger.info("[0043] Backfilled authors from distinct book authors.")

    # ── 4. Backfill books.author_id ──────────────────────────────────────
    if "authors" in tables and "books" in tables:
        with _safe_step(conn, "backfill books.author_id"):
            conn.execute(
                sa.text(
                    "UPDATE books b SET author_id = a.id "
                    "FROM authors a "
                    "WHERE a.tenant_id = b.tenant_id "
                    "  AND a.name_normalized = btrim(b.author) "
                    "  AND btrim(b.author) IS NOT NULL AND btrim(b.author) <> ''"
                )
            )
            logger.info("[0043] Linked books.author_id to backfilled authors.")


def downgrade() -> None:
    conn = op.get_bind()
    tables = set(sa.inspect(conn).get_table_names())

    if "books" in tables:
        book_cols = {c["name"] for c in sa.inspect(conn).get_columns("books")}
        if "author_id" in book_cols:
            with _safe_step(conn, "drop ix_books_author_id"):
                op.drop_index("ix_books_author_id", table_name="books")
            with _safe_step(conn, "drop fk_books_author_id"):
                op.drop_constraint("fk_books_author_id", "books", type_="foreignkey")
            with _safe_step(conn, "drop books.author_id"):
                op.drop_column("books", "author_id")

    if "authors" in tables:
        with _safe_step(conn, "drop authors"):
            op.drop_table("authors")
