"""Add cover_url column to books table.

Stores the universal HTTPS URL for the book's cover image (typically
from Cloudflare R2).  Frontend uses this for cover thumbnails instead
of the file_url proxy hack.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "0029"
down_revision: str | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    columns = {c["name"] for c in inspect(op.get_bind()).get_columns("books")}
    if "cover_url" not in columns:
        op.add_column(
            "books",
            sa.Column("cover_url", sa.Text(), nullable=True),
        )


def downgrade() -> None:
    op.drop_column("books", "cover_url")
