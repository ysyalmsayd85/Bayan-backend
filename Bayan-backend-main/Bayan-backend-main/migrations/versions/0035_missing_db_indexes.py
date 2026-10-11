"""Add missing database indexes identified in Phase 2.4 audit.

Indexes added:

  * ``book_requests.book_id`` — support lookup of pending requests
    by book (used by the notification fan-out path).
  * ``conversations.updated_at`` — support sorting conversations
    by last-update time without filtering on a specific user.
  * ``chat_messages.created_at`` — support time-range queries
    and chronological ordering across conversations.

The ``notification_outbox.status`` index already exists as
``ix_notification_outbox_status`` (created in migration 0018).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

logger = logging.getLogger("alembic.migration.0035")

revision: str = "0035"
down_revision: str | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    conn = op.get_bind()

    # All statements are idempotent (CREATE INDEX IF NOT EXISTS), so any
    # failure is a real DB problem and must surface loudly (P4-2).
    # 1. book_requests.book_id
    conn.execute(sa.text("CREATE INDEX IF NOT EXISTS idx_book_requests_book_id ON book_requests (book_id)"))

    # 2. conversations.updated_at
    conn.execute(sa.text("CREATE INDEX IF NOT EXISTS idx_conversations_updated_at ON conversations (updated_at DESC)"))

    # 3. chat_messages.created_at
    conn.execute(sa.text("CREATE INDEX IF NOT EXISTS idx_chat_messages_created_at ON chat_messages (created_at DESC)"))


def downgrade() -> None:
    conn = op.get_bind()
    for idx in (
        "idx_book_requests_book_id",
        "idx_conversations_updated_at",
        "idx_chat_messages_created_at",
    ):
        try:
            conn.execute(sa.text(f"DROP INDEX IF EXISTS {idx}"))
        except Exception as exc:
            logger.warning("Migration 0035: could not drop index %s — %s", idx, exc)
