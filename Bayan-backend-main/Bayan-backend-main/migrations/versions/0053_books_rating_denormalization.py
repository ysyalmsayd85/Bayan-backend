"""Add average_rating and review_count denormalized columns to books (Stage 5.8).

Book-detail queries used to compute ``AVG(rating)`` inline over the ``reviews``
table on every read. These two columns cache the aggregate; the create/delete
review use cases maintain them with atomic single-statement updates, and the
get-book-reviews use case reads them directly.

Revision ID: 0053
Revises: 0052
Create Date: 2026-09-11
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

logger = logging.getLogger("alembic.migration.0053")

revision: str = "0053"
down_revision: str | None = "0052"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    columns = {c["name"] for c in inspect(op.get_bind()).get_columns("books")}
    # The ``0001`` baseline bootstraps ``books`` from the current ORM metadata,
    # which already carries these denormalized columns on a fresh DB — guard the
    # ALTERs so a fresh ``alembic upgrade head`` is idempotent.
    if "average_rating" not in columns:
        op.add_column(
            "books",
            sa.Column(
                "average_rating",
                sa.Float(),
                nullable=False,
                server_default=sa.text("0"),
                comment="Denormalized AVG(rating) over published reviews (Stage 5.8)",
            ),
        )
    if "review_count" not in columns:
        op.add_column(
            "books",
            sa.Column(
                "review_count",
                sa.Integer(),
                nullable=False,
                server_default=sa.text("0"),
                comment="Denormalized number of published reviews (Stage 5.8)",
            ),
        )
    # Backfill from existing reviews so pre-migration data is correct
    # without a recompute pass.
    op.execute(
        """
        UPDATE books b
        SET review_count = agg.cnt,
            average_rating = agg.avg_r
        FROM (
            SELECT book_id,
                   count(*)::int AS cnt,
                   round(avg(rating)::numeric, 4)::float8 AS avg_r
            FROM reviews
            GROUP BY book_id
        ) AS agg
        WHERE b.id = agg.book_id
        """
    )
    logger.info("[0053] books.average_rating / review_count added and backfilled.")


def downgrade() -> None:
    op.drop_column("books", "review_count")
    op.drop_column("books", "average_rating")
