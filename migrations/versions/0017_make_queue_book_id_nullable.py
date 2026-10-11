"""Make book_id nullable in daily_download_queue (D7 free-form support).

Allows queue items for free-form requests (book_id=None) so the harvester
can process books that do not yet exist in the catalogue, using the
title/author metadata stored on the queue item.

Idempotent — only alters if the column currently has NOT NULL.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)

    table_names = inspector.get_table_names()
    if "daily_download_queue" not in table_names:
        return

    cols = {c["name"]: c for c in inspector.get_columns("daily_download_queue")}

    if cols.get("book_id", {}).get("nullable") is False:  # type: ignore[call-overload]
        op.alter_column(
            "daily_download_queue",
            "book_id",
            existing_type=sa.BigInteger(),
            nullable=True,
        )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if "daily_download_queue" not in inspector.get_table_names():
        return
    op.alter_column(
        "daily_download_queue",
        "book_id",
        existing_type=sa.BigInteger(),
        nullable=False,
    )
