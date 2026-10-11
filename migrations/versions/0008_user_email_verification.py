"""Add email, email_verified, password_hash to user_accounts.

SAAS TRANSFORMATION — Phase 1, S5
──────────────────────────────────
Adds email verification fields to the ``user_accounts`` table
to support the email registration and verification flow.

Columns added:
  - email         (nullable VARCHAR)       — verified email address
  - email_verified (non-nullable BOOLEAN)   — flag set after successful
                                              verification; defaults to FALSE
  - password_hash (nullable VARCHAR)       — Argon2 password hash for
                                              email/password login
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.engine.reflection import Inspector

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _column_names(table: str) -> set[str]:
    inspector = Inspector.from_engine(op.get_bind())
    return {c["name"] for c in inspector.get_columns(table)}


def _index_names(table: str) -> set[str]:
    inspector = Inspector.from_engine(op.get_bind())
    return {i["name"] for i in inspector.get_indexes(table)}


def upgrade() -> None:
    columns = _column_names("user_accounts")

    if "email" not in columns:
        op.add_column(
            "user_accounts",
            sa.Column(
                "email",
                sa.String(320),
                nullable=True,
                comment="Verified email (S5)",
            ),
        )
    op.create_index("idx_user_accounts_email", "user_accounts", ["email"], if_not_exists=True)

    if "email_verified" not in columns:
        op.add_column(
            "user_accounts",
            sa.Column(
                "email_verified",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("false"),
                comment="Email verified flag (S5)",
            ),
        )

    if "password_hash" not in columns:
        op.add_column(
            "user_accounts",
            sa.Column(
                "password_hash",
                sa.String(256),
                nullable=True,
                comment="Argon2 password hash (S5)",
            ),
        )


def downgrade() -> None:
    columns = _column_names("user_accounts")
    indexes = _index_names("user_accounts")

    if "password_hash" in columns:
        op.drop_column("user_accounts", "password_hash")
    if "idx_user_accounts_email" in indexes:
        op.drop_index("idx_user_accounts_email", table_name="user_accounts")
    if "email_verified" in columns:
        op.drop_column("user_accounts", "email_verified")
    if "email" in columns:
        op.drop_column("user_accounts", "email")
