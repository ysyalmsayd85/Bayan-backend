"""Create session and audit tables: user_sessions, login_events.

BAYAN AUTH MIGRATION — Phase 3, Batch 3.B
──────────────────────────────────────────
Adds device/session tracking and login audit logging.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "user_sessions",
        sa.Column("id", sa.String(36), primary_key=True, comment="UUID-4 hex (SessionId)"),
        sa.Column(
            "user_id", sa.String(36), sa.ForeignKey("user_accounts.id", ondelete="CASCADE"), nullable=False, index=True
        ),
        sa.Column("device_name", sa.String(255), nullable=True),
        sa.Column("platform", sa.String(50), nullable=True),
        sa.Column("refresh_token_hash", sa.String(64), nullable=False, comment="SHA-256 hex of the refresh token"),
        sa.Column("ip_address", sa.String(45), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column("issued_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(), nullable=True, comment="Set when session is explicitly revoked"),
        sa.Column("last_seen_at", sa.DateTime(), nullable=True, comment="Last request timestamp"),
        if_not_exists=True,
    )

    op.create_table(
        "login_events",
        sa.Column("id", sa.String(36), primary_key=True, comment="UUID-4 hex (LoginEventId)"),
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("user_accounts.id", ondelete="SET NULL"),
            nullable=True,
            index=True,
            comment="UserId if resolved; NULL if provider lookup failed",
        ),
        sa.Column("provider", sa.String(50), nullable=False, comment="telegram | google | email"),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("failure_reason", sa.String(255), nullable=True, comment="Human-readable reason when success=False"),
        sa.Column("ip_address", sa.String(45), nullable=True),
        sa.Column("attempted_at", sa.DateTime(), server_default=sa.func.now(), nullable=False, index=True),
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_table("login_events")
    op.drop_table("user_sessions")
