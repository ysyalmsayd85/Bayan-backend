"""Add missing query-path database indexes (Stage 2.10).

Indexes added:

  * ``daily_checkins.checkin_date`` — day-level engagement reports.
  * ``content_reports.reporter_id`` — queries for a reporter's submissions.
  * ``review_helpful.user_id`` — find reviews a user marked helpful.
  * ``reader_bookmarks(user_id, book_id)`` — per-user/per-book bookmark
    lookups.
  * ``reader_notes(user_id, book_id)`` — per-user/per-book note lookups.
  * ``billing_events(tenant_id, created_at DESC)`` — tenant billing history
    (Stage 2.7 ``GET /billing/history``).
  * ``conversations(user_id, updated_at DESC)`` — conversation list ordering
    by last-update time per user.

Already-covered plan items (skipped as the existing index backs the query):

  * ``user_downloads(user_id)`` / ``(book_id)`` — single-column indexes exist.
  * ``self_pub_submissions(user_id)`` — single-column index exists; ``(status)``
    already added in migration 0027.
  * ``daily_checkins(user_id)`` — single-column index exists.
  * ``content_reports(status)`` — covered by ``ix_content_reports_status_created_at``
    (status prefix) from migration 0046.
  * ``review_helpful(review_id)`` — covered by the composite primary key prefix.
  * ``notification_preferences(user_id)`` — covered by the composite primary key.
  * ``reading_progress(user_id, book_id)`` — backed by the unique constraint
    ``uq_reading_progress_user_book``.
  * ``recently_viewed(user_id, viewed_at)`` — index exists (``ix_recently_viewed_user_id_viewed_at``).

Revision ID: 0050
Revises: 0049
Create Date: 2026-09-10
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0050"
down_revision: str | None = "0049"
branch_labels: str | None = None
depends_on: str | None = None


def _create_index(
    name: str,
    table: str,
    columns: list[str | sa.TextClause],
) -> None:
    op.create_index(name, table, columns, if_not_exists=True)


def upgrade() -> None:
    _create_index("ix_daily_checkins_checkin_date", "daily_checkins", ["checkin_date"])
    _create_index("ix_content_reports_reporter_id", "content_reports", ["reporter_id"])
    _create_index("ix_review_helpful_user_id", "review_helpful", ["user_id"])
    _create_index("ix_reader_bookmarks_user_id_book_id", "reader_bookmarks", ["user_id", "book_id"])
    _create_index("ix_reader_notes_user_id_book_id", "reader_notes", ["user_id", "book_id"])
    _create_index(
        "ix_billing_events_tenant_id_created_at",
        "billing_events",
        ["tenant_id", sa.text("created_at DESC")],
    )
    _create_index(
        "ix_conversations_user_id_updated_at",
        "conversations",
        ["user_id", sa.text("updated_at DESC")],
    )


def downgrade() -> None:
    for name in (
        "ix_conversations_user_id_updated_at",
        "ix_billing_events_tenant_id_created_at",
        "ix_reader_notes_user_id_book_id",
        "ix_reader_bookmarks_user_id_book_id",
        "ix_review_helpful_user_id",
        "ix_content_reports_reporter_id",
        "ix_daily_checkins_checkin_date",
    ):
        try:
            op.drop_index(name, table_name=None, if_exists=True)
        except Exception:
            # Some DBs reject DROP INDEX without a table when the index was
            # never created (e.g. partially-applied migrations). Keep going.
            pass
