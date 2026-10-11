"""Create notifications + notification_preferences tables.

Phase 2.5 — Notifications HTTP API.
notifications stores user-facing in-app notifications.
notification_preferences stores per-user per-type notification toggles.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "notifications",
        sa.Column("id", sa.String(36), primary_key=True, comment="UUID-4 hex"),
        sa.Column(
            "user_id", sa.String(36), sa.ForeignKey("user_accounts.id", ondelete="CASCADE"), nullable=False, index=True
        ),
        sa.Column("type", sa.String(50), nullable=False, comment="notification type key"),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("body", sa.Text(), server_default=""),
        sa.Column("is_read", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("payload", sa.JSON(), server_default="{}"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        if_not_exists=True,
    )

    op.create_table(
        "notification_preferences",
        sa.Column("user_id", sa.String(36), sa.ForeignKey("user_accounts.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("type", sa.String(50), primary_key=True, comment="notification type key"),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_table("notification_preferences")
    op.drop_table("notifications")
