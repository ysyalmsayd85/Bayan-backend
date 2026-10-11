"""Create chat_message_reactions (Stage 2.5).

Revision ID: 0048
Revises: 0047
Create Date: 2026-09-10
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0048"
down_revision: str | None = "0047"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "chat_message_reactions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.String(36),
            sa.ForeignKey("tenants.id"),
            nullable=False,
            server_default="00000000000000000000000000000000",
        ),
        sa.Column(
            "message_id",
            sa.String(36),
            sa.ForeignKey("chat_messages.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("user_accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reaction_type", sa.String(20), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint(
            "message_id",
            "user_id",
            "reaction_type",
            name="uq_chat_reaction_message_user_type",
        ),
    )
    op.create_index("ix_chat_reactions_message_id", "chat_message_reactions", ["message_id"])
    op.create_index("ix_chat_reactions_user_id", "chat_message_reactions", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_chat_reactions_user_id", table_name="chat_message_reactions")
    op.drop_index("ix_chat_reactions_message_id", table_name="chat_message_reactions")
    op.drop_table("chat_message_reactions")
