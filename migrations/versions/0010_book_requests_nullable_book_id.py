"""Make book_id nullable and add free-form request metadata (D7).

Allows ``book_id`` to be NULL so users can request books that are not
yet in the catalogue. The ``title``, ``author`` and ``notes`` columns
carry the free-form metadata per D7 of the API contract.

Idempotent — uses IF NOT EXISTS / IF EXISTS guards so running twice is safe.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)

    # Guard: table may not exist on a fresh database
    table_names = inspector.get_table_names()
    if "book_requests" not in table_names:
        return

    cols = {c["name"]: c for c in inspector.get_columns("book_requests")}

    if cols.get("book_id", {}).get("nullable") is False:  # type: ignore[call-overload]
        op.alter_column(
            "book_requests",
            "book_id",
            existing_type=sa.Integer(),
            nullable=True,
        )

    if "title" not in cols:
        op.add_column(
            "book_requests",
            sa.Column("title", sa.Text(), server_default=sa.text("''"), nullable=False),
        )
    if "author" not in cols:
        op.add_column(
            "book_requests",
            sa.Column("author", sa.Text(), server_default=sa.text("''"), nullable=False),
        )
    if "notes" not in cols:
        op.add_column(
            "book_requests",
            sa.Column("notes", sa.Text(), server_default=sa.text("''"), nullable=False),
        )


def downgrade() -> None:
    op.drop_column("book_requests", "notes")
    op.drop_column("book_requests", "author")
    op.drop_column("book_requests", "title")
    op.alter_column(
        "book_requests",
        "book_id",
        existing_type=sa.Integer(),
        nullable=False,
    )
