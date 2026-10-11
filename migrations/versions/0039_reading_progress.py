"""Create reading_progress table — P1-1 reading progress + resume synchronization.

One row per (user_id, book_id); UPSERT semantics on write so that
client book-activity writes are idempotent and the last position
survives page reloads on the API contract level.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

logger = logging.getLogger("alembic.migration.0039")

revision: str = "0039"
down_revision: str | None = "0038"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "reading_progress",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("user_accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "book_id",
            sa.Integer(),
            sa.ForeignKey("books.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("percent", sa.Float(), server_default="0.0", nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("user_id", "book_id", name="uq_reading_progress_user_book"),
        comment="Per-user reading position per book (one row per user/book)",
    )
    op.create_index(
        "ix_reading_progress_user_id",
        "reading_progress",
        ["user_id"],
    )
    op.create_index(
        "ix_reading_progress_book_id",
        "reading_progress",
        ["book_id"],
    )
    logger.info("[0039] reading_progress table created.")


def downgrade() -> None:
    op.drop_table("reading_progress")
