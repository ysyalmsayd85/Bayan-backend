"""Phase 1.2 — Add review report support to content_reports.

Add target_type and target_id columns to content_reports to support
reporting reviews in addition to books. Make book_id nullable since
review reports don't reference a book directly.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    columns = {c["name"] for c in inspect(op.get_bind()).get_columns("content_reports")}

    if "target_type" not in columns:
        op.add_column(
            "content_reports",
            sa.Column(
                "target_type",
                sa.String(30),
                server_default=sa.text("'book'"),
                nullable=False,
            ),
        )
    if "target_id" not in columns:
        op.add_column(
            "content_reports",
            sa.Column("target_id", sa.String(36), nullable=True),
        )
    op.create_index("ix_content_reports_target_id", "content_reports", ["target_id"], if_not_exists=True)

    # Make book_id nullable so review reports can omit it
    op.alter_column(
        "content_reports",
        "book_id",
        existing_type=sa.Integer(),
        nullable=True,
    )


def downgrade() -> None:
    op.drop_index("ix_content_reports_target_id", "content_reports")
    op.drop_column("content_reports", "target_id")
    op.drop_column("content_reports", "target_type")
    op.alter_column(
        "content_reports",
        "book_id",
        existing_type=sa.Integer(),
        nullable=False,
    )
