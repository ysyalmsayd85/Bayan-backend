"""Create central account tables: user_accounts, user_profiles, user_identities.

BAYAN AUTH MIGRATION — Phase 3, Batch 3.A
──────────────────────────────────────────
Creates the core identity tables that replace the legacy ``users`` table.
Legacy ``users`` remains intact during this phase; Phase 11 performs the
migration and switch-over.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    conn = op.get_bind()

    if not inspect(conn).has_table("user_accounts"):
        op.create_table(
            "user_accounts",
            sa.Column("id", sa.String(36), primary_key=True, comment="UUID-4 hex (UserId)"),
            sa.Column("display_name", sa.String(255), server_default="", nullable=False),
            sa.Column("avatar_url", sa.String(1024), nullable=True),
            sa.Column(
                "status",
                sa.String(20),
                server_default="active",
                nullable=False,
                comment="active | banned | pending_deletion",
            ),
            sa.Column("language", sa.String(10), server_default="ar", nullable=False),
            sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
            sa.Column(
                "deleted_at",
                sa.DateTime(),
                nullable=True,
                comment="Set when status → pending_deletion; 30-day grace period",
            ),
            if_not_exists=True,
        )

    if not inspect(conn).has_table("user_profiles"):
        op.create_table(
            "user_profiles",
            sa.Column(
                "user_id", sa.String(36), sa.ForeignKey("user_accounts.id", ondelete="CASCADE"), primary_key=True
            ),
            sa.Column("bio", sa.Text(), nullable=True),
            sa.Column("country", sa.String(100), nullable=True),
            sa.Column("timezone", sa.String(50), nullable=True),
            sa.Column("preferences", postgresql.JSONB(), server_default="{}", nullable=True),
            sa.Column("notification_settings", postgresql.JSONB(), server_default="{}", nullable=True),
            sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
            if_not_exists=True,
        )

    if not inspect(conn).has_table("user_identities"):
        op.create_table(
            "user_identities",
            sa.Column("id", sa.String(36), primary_key=True, comment="UUID-4 hex (IdentityId)"),
            sa.Column(
                "user_id",
                sa.String(36),
                sa.ForeignKey("user_accounts.id", ondelete="CASCADE"),
                nullable=False,
                index=True,
            ),
            sa.Column("provider", sa.String(50), nullable=False, comment="telegram | google | email"),
            sa.Column(
                "provider_identity",
                sa.String(255),
                nullable=False,
                comment="Provider-side user ID (TelegramId, GoogleSub, email)",
            ),
            sa.Column("provider_email", sa.String(255), nullable=True, comment="Email from the provider if available"),
            sa.Column("is_verified", sa.Boolean(), server_default="false", nullable=False),
            sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint("provider", "provider_identity", name="uq_identity_provider"),
            if_not_exists=True,
        )


def downgrade() -> None:
    conn = op.get_bind()

    if inspect(conn).has_table("user_identities"):
        op.drop_table("user_identities")
    if inspect(conn).has_table("user_profiles"):
        op.drop_table("user_profiles")
    if inspect(conn).has_table("user_accounts"):
        # Legacy baseline tables (e.g. book_requests) reference user_accounts,
        # so a plain DROP fails with DependentObjectsStillExistError (round-trip).
        op.execute("DROP TABLE IF EXISTS user_accounts CASCADE")
