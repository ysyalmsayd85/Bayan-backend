"""Phase 7 — Content supply expansion & compliance.

7.1: Add license/provenance/access_type columns to books.
7.2: Self-publishing submission table (author upload → moderation queue).
7.3: Content report/takedown table (report content → admin resolution).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _column_names(table: str) -> set[str]:
    return {c["name"] for c in inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    # ── 7.1: License / provenance on books ────────────────────────────────
    columns = _column_names("books")

    if "license_type" not in columns:
        op.add_column("books", sa.Column("license_type", sa.String(50), nullable=True))
    if "license_url" not in columns:
        op.add_column("books", sa.Column("license_url", sa.Text(), nullable=True))
    if "provenance_source" not in columns:
        op.add_column("books", sa.Column("provenance_source", sa.String(100), nullable=True))
    if "access_type" not in columns:
        op.add_column(
            "books",
            sa.Column(
                "access_type",
                sa.String(20),
                server_default=sa.text("'open'"),
                nullable=False,
            ),
        )
    if "submitted_by" not in columns:
        op.add_column("books", sa.Column("submitted_by", sa.String(36), nullable=True))

    op.create_index("ix_books_provenance_source", "books", ["provenance_source"], if_not_exists=True)
    op.create_index("ix_books_access_type", "books", ["access_type"], if_not_exists=True)

    # ── 7.3: Content reports ──────────────────────────────────────────────
    op.create_table(
        "content_reports",
        sa.Column("id", sa.String(36), primary_key=True, comment="UUID-4 hex"),
        sa.Column(
            "book_id",
            sa.Integer(),
            sa.ForeignKey("books.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "reporter_id",
            sa.String(36),
            sa.ForeignKey("user_accounts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("reason", sa.String(50), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "status",
            sa.String(30),
            server_default=sa.text("'open'"),
            nullable=False,
        ),
        sa.Column("resolved_by", sa.String(36), nullable=True),
        sa.Column("resolution_note", sa.Text(), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        if_not_exists=True,
    )

    op.create_index("ix_content_reports_status", "content_reports", ["status"], if_not_exists=True)

    # ── 7.2: Self-publishing submissions ──────────────────────────────────
    op.create_table(
        "self_pub_submissions",
        sa.Column("id", sa.String(36), primary_key=True, comment="UUID-4 hex"),
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("user_accounts.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("author", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("tags", sa.Text(), server_default="", nullable=False),
        sa.Column("category_id", sa.Integer(), nullable=True),
        sa.Column("file_url", sa.Text(), nullable=False),
        sa.Column("file_size_mb", sa.Float(), server_default=sa.text("0"), nullable=False),
        sa.Column("license_type", sa.String(50), nullable=False),
        sa.Column("license_url", sa.Text(), nullable=True),
        sa.Column(
            "status",
            sa.String(30),
            server_default=sa.text("'pending'"),
            nullable=False,
        ),
        sa.Column("reviewed_by", sa.String(36), nullable=True),
        sa.Column("review_note", sa.Text(), server_default="", nullable=False),
        sa.Column("book_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        if_not_exists=True,
    )

    op.create_index("ix_self_pub_submissions_status", "self_pub_submissions", ["status"], if_not_exists=True)
    op.create_index("ix_self_pub_submissions_user", "self_pub_submissions", ["user_id"], if_not_exists=True)


def downgrade() -> None:
    op.drop_table("self_pub_submissions")
    op.drop_table("content_reports")
    op.drop_index("ix_books_access_type", "books")
    op.drop_index("ix_books_provenance_source", "books")
    op.drop_column("books", "submitted_by")
    op.drop_column("books", "access_type")
    op.drop_column("books", "provenance_source")
    op.drop_column("books", "license_url")
    op.drop_column("books", "license_type")
