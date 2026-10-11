"""Create reader tables: bookmarks, reader_notes, book_contents.

Phase 2.3 — Reader feature (bookmarks, notes, book content extraction cache).
All tables live in the shared auth schema.
bookmarks and reader_notes reference user_accounts.id via foreign keys.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "reader_bookmarks",
        sa.Column("id", sa.String(36), primary_key=True, comment="UUID-4 hex"),
        sa.Column(
            "user_id", sa.String(36), sa.ForeignKey("user_accounts.id", ondelete="CASCADE"), nullable=False, index=True
        ),
        sa.Column("book_id", sa.String(36), nullable=False, index=True),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("label", sa.Text(), server_default=""),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        if_not_exists=True,
    )

    op.create_table(
        "reader_notes",
        sa.Column("id", sa.String(36), primary_key=True, comment="UUID-4 hex"),
        sa.Column(
            "user_id", sa.String(36), sa.ForeignKey("user_accounts.id", ondelete="CASCADE"), nullable=False, index=True
        ),
        sa.Column("book_id", sa.String(36), nullable=False, index=True),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("quote", sa.Text(), server_default=""),
        sa.Column("note", sa.Text(), server_default=""),
        sa.Column("color", sa.String(20), server_default="yellow"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        if_not_exists=True,
    )

    op.create_table(
        "book_contents",
        sa.Column("book_id", sa.String(36), primary_key=True),
        sa.Column("paragraphs", sa.JSON(), server_default="[]"),
        sa.Column("total_paragraphs", sa.Integer(), server_default="0"),
        sa.Column("chapters", sa.JSON(), server_default="[]"),
        sa.Column("extracted_at", sa.DateTime(), nullable=True),
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_table("book_contents")
    op.drop_table("reader_notes")
    op.drop_table("reader_bookmarks")
