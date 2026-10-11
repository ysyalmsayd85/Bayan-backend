"""Add chat_messages.deleted soft-delete flag (Stage 2.6).

Revision ID: 0049
Revises: 0048
Create Date: 2026-09-10
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0049"
down_revision: str | None = "0048"
branch_labels: str | None = None
depends_on: str | None = None

_INDEX_NAME = "ix_chat_messages_deleted"


def upgrade() -> None:
    op.add_column(
        "chat_messages",
        sa.Column(
            "deleted",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
            comment="Soft-delete flag — Stage 2.6",
        ),
    )
    op.alter_column("chat_messages", "content", existing_type=sa.Text(), nullable=True)
    op.create_index(_INDEX_NAME, "chat_messages", ["deleted"])


def downgrade() -> None:
    op.drop_index(_INDEX_NAME, table_name="chat_messages")
    op.alter_column("chat_messages", "content", existing_type=sa.Text(), nullable=False)
    op.drop_column("chat_messages", "deleted")
