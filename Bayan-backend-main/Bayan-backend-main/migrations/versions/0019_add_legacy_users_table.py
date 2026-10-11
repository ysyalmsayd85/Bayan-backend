"""Create users table (legacy pre-applied table was missing).

The users table stores legacy Telegram user records. It is used as a
fallback by SqlalchemyIdentityResolver when the new auth-domain
user_identities/user_accounts tables have not been populated for a
given provider identity.

This table was documented as "pre-applied" in baseline revision 0001
but was never actually created in the target database.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("telegram_id", sa.BigInteger(), unique=True, nullable=False),
        sa.Column("username", sa.String(255), nullable=True),
        sa.Column("full_name", sa.String(255), nullable=True),
        sa.Column("role", sa.String(50), server_default="user"),
        sa.Column(
            "tenant_id",
            sa.String(36),
            server_default="00000000000000000000000000000000",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        if_not_exists=True,
    )
    op.create_index("ix_users_telegram_id", "users", ["telegram_id"], if_not_exists=True)


def downgrade() -> None:
    op.drop_index("ix_users_telegram_id")
    op.drop_table("users")
