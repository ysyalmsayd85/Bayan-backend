"""Create personal library tables: saved_books, collections, collection_books, recently_viewed.

Phase 2.2 — Personal library feature.  All four tables live in the shared
auth schema and reference user_accounts.id via foreign keys.

Revision ID: 0011
Revises: 0010
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "saved_books",
        sa.Column("user_id", sa.String(36), sa.ForeignKey("user_accounts.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("book_id", sa.String(36), primary_key=True, comment="UUID-4 hex (BookId)"),
        sa.Column("saved_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        if_not_exists=True,
    )

    op.create_table(
        "collections",
        sa.Column("id", sa.String(36), primary_key=True, comment="UUID-4 hex (CollectionId)"),
        sa.Column(
            "user_id", sa.String(36), sa.ForeignKey("user_accounts.id", ondelete="CASCADE"), nullable=False, index=True
        ),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), server_default=""),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        if_not_exists=True,
    )

    op.create_table(
        "collection_books",
        sa.Column(
            "collection_id", sa.String(36), sa.ForeignKey("collections.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("book_id", sa.String(36), primary_key=True, comment="UUID-4 hex (BookId)"),
        sa.Column("added_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        if_not_exists=True,
    )

    op.create_table(
        "recently_viewed",
        sa.Column("user_id", sa.String(36), sa.ForeignKey("user_accounts.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("book_id", sa.String(36), primary_key=True, comment="UUID-4 hex (BookId)"),
        sa.Column("viewed_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_table("recently_viewed")
    op.drop_table("collection_books")
    op.drop_table("collections")
    op.drop_table("saved_books")
