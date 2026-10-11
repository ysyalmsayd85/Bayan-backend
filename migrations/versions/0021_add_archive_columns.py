"""Add kind, parent_job_id, classification_hint to book_ingestion_jobs.

Phase 6 — Archive ingestion: distinguishes 'file' vs 'archive' jobs,
links child jobs back to their parent archive job, and carries a category
hint from folder names in the archive.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.engine.reflection import Inspector

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _column_names(table: str) -> set[str]:
    inspector = Inspector.from_engine(op.get_bind())
    return {c["name"] for c in inspector.get_columns(table)}


def _index_names(table: str) -> set[str]:
    inspector = Inspector.from_engine(op.get_bind())
    return {i["name"] for i in inspector.get_indexes(table)}


def upgrade() -> None:
    columns = _column_names("book_ingestion_jobs")

    if "kind" not in columns:
        op.add_column(
            "book_ingestion_jobs",
            sa.Column("kind", sa.String(20), nullable=False, server_default="file"),
        )
    if "parent_job_id" not in columns:
        op.add_column(
            "book_ingestion_jobs",
            sa.Column("parent_job_id", sa.String(36), nullable=True),
        )
    if "classification_hint" not in columns:
        op.add_column(
            "book_ingestion_jobs",
            sa.Column("classification_hint", sa.Text(), nullable=True),
        )
    op.create_index(
        "ix_book_ingestion_jobs_parent_job_id",
        "book_ingestion_jobs",
        ["parent_job_id"],
        if_not_exists=True,
    )


def downgrade() -> None:
    columns = _column_names("book_ingestion_jobs")
    indexes = _index_names("book_ingestion_jobs")

    if "ix_book_ingestion_jobs_parent_job_id" in indexes:
        op.drop_index("ix_book_ingestion_jobs_parent_job_id", table_name="book_ingestion_jobs")
    if "classification_hint" in columns:
        op.drop_column("book_ingestion_jobs", "classification_hint")
    if "parent_job_id" in columns:
        op.drop_column("book_ingestion_jobs", "parent_job_id")
    if "kind" in columns:
        op.drop_column("book_ingestion_jobs", "kind")
