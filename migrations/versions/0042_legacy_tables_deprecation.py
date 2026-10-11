"""Deprecation comments for remaining legacy tables + notification_outbox UUID columns.

This migration:
1. Adds deprecation table comments to ``admin_audit_log``, ``daily_download_queue``,
   ``users_logs``, and ``notification_outbox`` (completing the work started in 0032
   which covered ``users``, ``users_profiles``, ``banned_users``, ``admins``).
2. Adds nullable ``user_id_uuid`` / ``book_id_uuid`` VARCHAR(36) columns to
   ``notification_outbox`` so future producers can write UUID-style IDs from the
   new ``user_accounts`` / ``books`` tables.  Existing BIGINT columns are retained
   for backward compatibility with Telegram-legacy producers.

Notes
-----
- **No columns are dropped.** All changes are additive / comment-only.
- Every statement is wrapped in a savepoint so a failure on one table is logged
  and skipped rather than aborting the migration.
- ``downgrade()`` reverses comments and drops the new UUID columns.
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

logger = logging.getLogger("alembic.migration.0042")

revision: str = "0042"
down_revision: str | None = "0041"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _escape_sql_literal(value: str) -> str:
    """Escape a value for inlining into SQL (single quotes doubled)."""
    return value.replace("'", "''")


@contextlib.contextmanager
def _safe_step(conn: sa.Connection, label: str) -> object:
    """Run a body inside a SAVEPOINT so a failure never aborts the transaction."""
    try:
        with conn.begin_nested():
            yield
    except Exception as exc:
        logger.warning("Migration 0042: step '%s' failed and was skipped — %s", label, exc)


_DEPRECATION_COMMENTS: dict[str, str] = {
    "admin_audit_log": (
        "DEPRECATED — Legacy admin audit trail (BigInteger actor IDs). "
        "Migrate to the new audit_events table with UUID-based actor references."
    ),
    "daily_download_queue": (
        "DEPRECATED — Legacy download queue (BigInteger book IDs). "
        "Migrate to the new ingestion_jobs table with UUID-based references."
    ),
    "users_logs": (
        "DEPRECATED — Legacy user activity log. Migrate to user_sessions / login_events for structured audit data."
    ),
    "notification_outbox": (
        "DEPRECATED — Legacy notification outbox (BIGINT user_id/book_id). "
        "New producers should use user_id_uuid / book_id_uuid VARCHAR columns. "
        "Will be removed once all producers are migrated to UUID-based IDs."
    ),
}


def upgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    tables = set(insp.get_table_names())

    # ── 1. Deprecation comments on remaining legacy tables ──────────────
    for table, comment in _DEPRECATION_COMMENTS.items():
        if table not in tables:
            continue
        with _safe_step(conn, f"comment {table}"):
            conn.execute(sa.text(f"COMMENT ON TABLE {table} IS '{_escape_sql_literal(comment)}'"))
            logger.info("[0042] Added deprecation comment to %s.", table)

    # ── 2. notification_outbox: add UUID-compatible columns ─────────────
    if "notification_outbox" in tables:
        outbox_cols = {c["name"] for c in insp.get_columns("notification_outbox")}

        if "user_id_uuid" not in outbox_cols:
            with _safe_step(conn, "add user_id_uuid"):
                op.add_column(
                    "notification_outbox",
                    sa.Column("user_id_uuid", sa.String(36), nullable=True),
                )
                logger.info("[0042] Added user_id_uuid VARCHAR(36) to notification_outbox.")

        if "book_id_uuid" not in outbox_cols:
            with _safe_step(conn, "add book_id_uuid"):
                op.add_column(
                    "notification_outbox",
                    sa.Column("book_id_uuid", sa.String(36), nullable=True),
                )
                logger.info("[0042] Added book_id_uuid VARCHAR(36) to notification_outbox.")

        # Add column-level deprecation comments on the BIGINT columns
        with _safe_step(conn, "comment notification_outbox.user_id"):
            conn.execute(
                sa.text(
                    "COMMENT ON COLUMN notification_outbox.user_id IS "
                    "'DEPRECATED BIGINT — legacy Telegram numeric ID. "
                    "Use user_id_uuid (VARCHAR(36)) for new UUID-based producers.'"
                )
            )

        with _safe_step(conn, "comment notification_outbox.book_id"):
            conn.execute(
                sa.text(
                    "COMMENT ON COLUMN notification_outbox.book_id IS "
                    "'DEPRECATED BIGINT — legacy integer book ID. "
                    "Use book_id_uuid (VARCHAR(36)) for new UUID-based producers.'"
                )
            )


def downgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    tables = set(insp.get_table_names())

    # Remove deprecation comments
    all_tables = list(_DEPRECATION_COMMENTS.keys()) + (
        ["notification_outbox"] if "notification_outbox" in tables else []
    )
    for table in all_tables:
        if table not in tables:
            continue
        with _safe_step(conn, f"uncomment {table}"):
            conn.execute(sa.text(f"COMMENT ON TABLE {table} IS NULL"))

    # Drop the UUID columns added in this migration
    if "notification_outbox" in tables:
        outbox_cols = {c["name"] for c in insp.get_columns("notification_outbox")}
        if "user_id_uuid" in outbox_cols:
            with _safe_step(conn, "drop user_id_uuid"):
                op.drop_column("notification_outbox", "user_id_uuid")
        if "book_id_uuid" in outbox_cols:
            with _safe_step(conn, "drop book_id_uuid"):
                op.drop_column("notification_outbox", "book_id_uuid")

    # Remove column-level comments
    if "notification_outbox" in tables:
        with _safe_step(conn, "uncomment notification_outbox.user_id"):
            conn.execute(sa.text("COMMENT ON COLUMN notification_outbox.user_id IS NULL"))
        with _safe_step(conn, "uncomment notification_outbox.book_id"):
            conn.execute(sa.text("COMMENT ON COLUMN notification_outbox.book_id IS NULL"))
