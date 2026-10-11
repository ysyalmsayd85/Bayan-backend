"""Phase 5 — chat conversations + streaming support.

Revision ID: 0025
Revises: 0024
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

logger = logging.getLogger("alembic.migration.0025")

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── Create conversations table ──────────────────────────────────────────
    op.create_table(
        "conversations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("user_accounts.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("title", sa.String(200), nullable=False, server_default="New conversation"),
        sa.Column("is_pinned", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
        ),
        if_not_exists=True,
    )
    op.create_index(
        "ix_conversations_user_updated",
        "conversations",
        ["user_id", sa.text("updated_at DESC")],
        if_not_exists=True,
    )

    # ── Add conversation_id FK to chat_messages ─────────────────────────────
    chat_message_columns = {c["name"] for c in inspect(op.get_bind()).get_columns("chat_messages")}
    if "conversation_id" not in chat_message_columns:
        op.add_column(
            "chat_messages",
            sa.Column("conversation_id", sa.String(36), nullable=True),
        )
    try:
        op.create_foreign_key(
            "fk_chat_messages_conversation_id",
            "chat_messages",
            "conversations",
            ["conversation_id"],
            ["id"],
            ondelete="CASCADE",
        )
    except Exception as exc:
        logger.warning(
            "Migration 0025: FK fk_chat_messages_conversation_id skipped — %s",
            exc,
        )
    op.create_index(
        "ix_chat_messages_conversation_id",
        "chat_messages",
        ["conversation_id"],
        if_not_exists=True,
    )

    # ── Backfill: create a default conversation per user with existing msgs ─
    conn = op.get_bind()
    users_with_msgs = conn.execute(
        sa.text("SELECT DISTINCT user_id FROM chat_messages WHERE conversation_id IS NULL")
    ).fetchall()

    for (user_id,) in users_with_msgs:
        conv_id = uuid.uuid4().hex
        now = datetime.utcnow()
        conn.execute(
            sa.text(
                "INSERT INTO conversations (id, user_id, title, is_pinned, is_archived, created_at, updated_at) "
                "VALUES (:id, :user_id, 'Chat history', false, false, :now, :now)"
            ),
            {"id": conv_id, "user_id": user_id, "now": now},
        )
        conn.execute(
            sa.text(
                "UPDATE chat_messages SET conversation_id = :conv_id WHERE user_id = :user_id AND conversation_id IS NULL"
            ),
            {"conv_id": conv_id, "user_id": user_id},
        )


def downgrade() -> None:
    op.drop_index("ix_chat_messages_conversation_id", table_name="chat_messages")
    op.drop_constraint("fk_chat_messages_conversation_id", "chat_messages", type_="foreignkey")
    op.drop_column("chat_messages", "conversation_id")
    op.drop_index("ix_conversations_user_updated", table_name="conversations")
    op.drop_table("conversations")
