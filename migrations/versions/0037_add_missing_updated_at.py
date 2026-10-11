"""Add missing updated_at columns to tables identified in audit.

Tables without updated_at:
  - notifications, notification_preferences
  - reader_bookmarks, reader_notes, book_contents
  - chat_messages, content_reports, self_pub_submissions
  - review_helpful, categories
  - saved_books, collections, collection_books, recently_viewed
  - user_roles, role_permissions, user_profiles

All get updated_at TIMESTAMP WITH TIME ZONE DEFAULT now().
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

logger = logging.getLogger("alembic.migration.0037")

revision: str = "0037"
down_revision: str | None = "0036"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = [
    "notifications",
    "notification_preferences",
    "reader_bookmarks",
    "reader_notes",
    "book_contents",
    "chat_messages",
    "content_reports",
    "self_pub_submissions",
    "review_helpful",
    "categories",
    "saved_books",
    "collections",
    "collection_books",
    "recently_viewed",
    "user_roles",
    "role_permissions",
    "user_profiles",
]


def upgrade() -> None:
    conn = op.get_bind()
    for table in _TABLES:
        # Idempotent and fail-loudly: ADD COLUMN IF NOT EXISTS is safe to run
        # multiple times, so a failure here is a real DB problem (P4-2).
        conn.execute(
            sa.text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()")
        )
        logger.info("Ensured updated_at on %s", table)


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    for table in _TABLES:
        current_columns = {c["name"] for c in inspector.get_columns(table)}
        if "updated_at" not in current_columns:
            logger.info("No updated_at on %s; skipping", table)
            continue
        op.drop_column(table, "updated_at")
        logger.info("Dropped updated_at from %s", table)
