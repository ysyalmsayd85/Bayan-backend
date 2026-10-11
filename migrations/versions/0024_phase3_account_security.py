"""Phase 3: account-security features — password reset, email change, 2FA, preferences.

Adds:
  - ``user_accounts.pending_email`` + ``pending_email_verification_code`` columns
    for the change-email flow.
  - ``user_totp`` table for TOTP 2FA secrets.
  - ``recovery_codes`` table for one-time 2FA recovery codes.
  - ``user_preferences`` table for extended user preferences (JSONB).

Revision ID: 0024
Revises: 0023
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _column_names(table: str) -> set[str]:
    return {c["name"] for c in inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    # ── user_accounts: pending email columns ──────────────────────────────────
    columns = _column_names("user_accounts")

    if "pending_email" not in columns:
        op.add_column(
            "user_accounts",
            sa.Column(
                "pending_email",
                sa.String(320),
                nullable=True,
                comment="New email awaiting verification (Phase 3.2)",
            ),
        )
    if "pending_email_code" not in columns:
        op.add_column(
            "user_accounts",
            sa.Column(
                "pending_email_code",
                sa.String(10),
                nullable=True,
                comment="Verification code for the pending email",
            ),
        )
    if "pending_email_code_expires_at" not in columns:
        op.add_column(
            "user_accounts",
            sa.Column(
                "pending_email_code_expires_at",
                sa.DateTime(timezone=True),
                nullable=True,
                comment="Expiry of the pending email verification code",
            ),
        )

    # ── user_totp: TOTP 2FA secrets ───────────────────────────────────────────
    op.create_table(
        "user_totp",
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("user_accounts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "tenant_id",
            sa.String(36),
            nullable=False,
            server_default="00000000000000000000000000000000",
        ),
        sa.Column(
            "secret_encrypted",
            sa.Text(),
            nullable=False,
            comment="AES-encrypted TOTP secret",
        ),
        sa.Column(
            "enabled",
            sa.Boolean(),
            nullable=False,
            server_default="false",
            comment="True once the user has confirmed a valid TOTP code",
        ),
        sa.Column(
            "confirmed_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="Timestamp when2FA was confirmed",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        if_not_exists=True,
    )

    # ── recovery_codes: one-time 2FA recovery codes ───────────────────────────
    op.create_table(
        "recovery_codes",
        sa.Column(
            "id",
            sa.String(36),
            primary_key=True,
            comment="UUID-4 hex",
        ),
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("user_accounts.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "code_hash",
            sa.String(256),
            nullable=False,
            comment="Argon2 hash of the recovery code",
        ),
        sa.Column(
            "used",
            sa.Boolean(),
            nullable=False,
            server_default="false",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        if_not_exists=True,
    )

    # ── user_preferences: extended user preferences (JSONB) ───────────────────
    op.create_table(
        "user_preferences",
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("user_accounts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "tenant_id",
            sa.String(36),
            nullable=False,
            server_default="00000000000000000000000000000000",
        ),
        sa.Column(
            "prefs",
            JSONB(),
            nullable=False,
            server_default="{}",
            comment="JSONB blob of user preferences",
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        if_not_exists=True,
    )


def downgrade() -> None:
    inspector = inspect(op.get_bind())
    tables = set(inspector.get_table_names())

    for table in ("user_preferences", "recovery_codes", "user_totp"):
        if table in tables:
            op.drop_table(table)

    columns = {c["name"] for c in inspector.get_columns("user_accounts")}
    for column in ("pending_email_code_expires_at", "pending_email_code", "pending_email"):
        if column in columns:
            op.drop_column("user_accounts", column)
