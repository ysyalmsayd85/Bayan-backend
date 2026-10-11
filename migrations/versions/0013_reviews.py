"""Create reviews tables: reviews + review_helpful.

Phase 2.4 — Reviews feature. reviews table has a unique constraint on
(user_id, book_id) to enforce one review per book per user.
review_helpful tracks which users found a review helpful (idempotent).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "reviews",
        sa.Column("id", sa.String(36), primary_key=True, comment="UUID-4 hex"),
        sa.Column(
            "user_id", sa.String(36), sa.ForeignKey("user_accounts.id", ondelete="CASCADE"), nullable=False, index=True
        ),
        sa.Column("book_id", sa.String(36), nullable=False, index=True),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), server_default=""),
        sa.Column("helpful_count", sa.Integer(), server_default="0"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "book_id", name="uq_user_book_review"),
        if_not_exists=True,
    )

    op.create_table(
        "review_helpful",
        sa.Column("review_id", sa.String(36), sa.ForeignKey("reviews.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("user_accounts.id", ondelete="CASCADE"), primary_key=True),
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_table("review_helpful")
    op.drop_table("reviews")
