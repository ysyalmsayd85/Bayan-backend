"""Add expires_at column to api_keys.

Adds an optional expiration timestamp to API keys. When set,
the key is rejected by the authentication layer if the current
time is past expires_at.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS api_keys (
            id VARCHAR(36) PRIMARY KEY,
            tenant_id VARCHAR(36) NOT NULL,
            created_by VARCHAR(36) NOT NULL,
            name VARCHAR(255) NOT NULL,
            key_hash VARCHAR(64) NOT NULL UNIQUE,
            key_prefix VARCHAR(20) NOT NULL,
            scopes TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
            expires_at TIMESTAMP WITH TIME ZONE,
            is_active BOOLEAN NOT NULL DEFAULT true,
            created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
            last_used_at TIMESTAMP WITH TIME ZONE
        )
        """
    )


def downgrade() -> None:
    op.drop_table("api_keys")
