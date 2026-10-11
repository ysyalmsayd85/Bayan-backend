"""Ensure legacy tables exist under Alembic management.

These tables were originally created out-of-band and assumed "pre-applied"
by the baseline migration 0001. This migration explicitly creates them
if they don't exist, bringing them under Alembic management.

Tables: admin_audit_log, daily_download_queue, users_profiles,
        banned_users, categories, notification_outbox.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

logger = logging.getLogger("alembic.migration.0030")

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _table_exists(conn: sa.Connection, name: str) -> bool:
    result = conn.execute(
        sa.text("SELECT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = :name)"),
        {"name": name},
    ).scalar()
    return bool(result)


def upgrade() -> None:
    conn = op.get_bind()

    # ── admin_audit_log ─────────────────────────────────────────────
    if not _table_exists(conn, "admin_audit_log"):
        op.create_table(
            "admin_audit_log",
            sa.Column("event_id", sa.String(36), primary_key=True),
            sa.Column("actor_id", sa.BigInteger(), nullable=False),
            sa.Column("action", sa.Text(), nullable=False),
            sa.Column("target_id", sa.BigInteger(), nullable=True),
            sa.Column("details", postgresql.JSONB(), nullable=True),
            sa.Column("timestamp", sa.DateTime(), nullable=False),
            sa.Column("tenant_id", sa.String(36), nullable=False, server_default="00000000000000000000000000000000"),
            sa.Column("hmac_signature", sa.String(64), nullable=True),
            if_not_exists=True,
        )
        op.create_index("ix_admin_audit_log_actor_id", "admin_audit_log", ["actor_id"], if_not_exists=True)

    # ── daily_download_queue ────────────────────────────────────────
    if not _table_exists(conn, "daily_download_queue"):
        op.create_table(
            "daily_download_queue",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("book_id", sa.BigInteger(), nullable=True),
            sa.Column("source", sa.Text(), nullable=False),
            sa.Column("status", sa.Text(), nullable=False),
            sa.Column("title", sa.Text(), server_default=""),
            sa.Column("author", sa.Text(), server_default=""),
            sa.Column("retries", sa.Integer(), server_default=sa.text("0")),
            sa.Column("added_date", sa.DateTime(), server_default=sa.func.now()),
            sa.Column("tenant_id", sa.String(36), nullable=False, server_default="00000000000000000000000000000000"),
            if_not_exists=True,
        )

    # ── users_profiles (legacy) ─────────────────────────────────────
    if not _table_exists(conn, "users_profiles"):
        op.create_table(
            "users_profiles",
            sa.Column("user_id", sa.BigInteger(), primary_key=True),
            sa.Column("username", sa.Text(), nullable=True),
            sa.Column("first_name", sa.Text(), nullable=False),
            sa.Column("last_name", sa.Text(), nullable=True),
            sa.Column("profile_jsonb", postgresql.JSONB(), nullable=True),
            sa.Column("preferred_style", sa.Text(), nullable=True),
            sa.Column("favorite_genre", sa.Text(), nullable=True),
            sa.Column("joined_at", sa.DateTime(), nullable=True),
            sa.Column("last_seen_at", sa.DateTime(), nullable=True),
            sa.Column("is_banned", sa.Boolean(), server_default=sa.text("false")),
            sa.Column("tenant_id", sa.String(36), nullable=False, server_default="00000000000000000000000000000000"),
            if_not_exists=True,
        )

    # ── banned_users ────────────────────────────────────────────────
    if not _table_exists(conn, "banned_users"):
        op.create_table(
            "banned_users",
            sa.Column("user_id", sa.BigInteger(), primary_key=True),
            if_not_exists=True,
        )

    # ── categories ──────────────────────────────────────────────────
    if not _table_exists(conn, "categories"):
        op.create_table(
            "categories",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("name", sa.Text(), nullable=False),
            sa.Column("parent_id", sa.Integer(), nullable=True),
            sa.Column("tenant_id", sa.String(36), nullable=False, server_default="00000000000000000000000000000000"),
            if_not_exists=True,
        )
        try:
            op.create_foreign_key(
                "fk_categories_parent",
                "categories",
                "categories",
                ["parent_id"],
                ["id"],
                ondelete="CASCADE",
            )
        except Exception as exc:
            logger.warning(
                "Migration 0030: FK fk_categories_parent skipped — %s",
                exc,
            )

    # ── notification_outbox ─────────────────────────────────────────
    if not _table_exists(conn, "notification_outbox"):
        op.create_table(
            "notification_outbox",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.BigInteger(), nullable=False),
            sa.Column("book_id", sa.BigInteger(), nullable=False),
            sa.Column("title", sa.Text(), server_default=""),
            sa.Column("author", sa.Text(), server_default=""),
            sa.Column("file_url", sa.Text(), nullable=True),
            sa.Column("legacy_file_id", sa.Text(), nullable=True),
            sa.Column("requested_lang", sa.Text(), server_default="ar"),
            sa.Column("found_lang", sa.Text(), server_default="ar"),
            sa.Column("status", sa.Text(), server_default="pending"),
            sa.Column("attempts", sa.Integer(), server_default=sa.text("0")),
            sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
            sa.Column("delivered_at", sa.DateTime(), nullable=True),
            sa.Column("tenant_id", sa.String(36), nullable=False, server_default="00000000000000000000000000000000"),
            if_not_exists=True,
        )


def downgrade() -> None:
    conn = op.get_bind()

    if _table_exists(conn, "notification_outbox"):
        op.drop_table("notification_outbox")
    if _table_exists(conn, "categories"):
        op.execute("DROP TABLE IF EXISTS categories CASCADE")
    if _table_exists(conn, "banned_users"):
        op.drop_table("banned_users")
    if _table_exists(conn, "users_profiles"):
        op.drop_table("users_profiles")
    if _table_exists(conn, "daily_download_queue"):
        op.drop_table("daily_download_queue")
    if _table_exists(conn, "admin_audit_log"):
        op.drop_index("ix_admin_audit_log_actor_id", table_name="admin_audit_log")
        op.drop_table("admin_audit_log")
