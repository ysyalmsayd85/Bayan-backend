"""Lengthen refresh_token_hash column for Argon2 hashes.

Argon2id produces ~98-character hashes, but the column was sized at
String(64) from the original SHA-256 design.  Bump to String(200) to
match the SQLAlchemy model definition.

Revision ID: 0023
Revises: 0022
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.alter_column(
        "user_sessions",
        "refresh_token_hash",
        type_=sa.String(200),
        existing_type=sa.String(64),
        existing_nullable=False,
        comment="Hash of the refresh token (Argon2id encoded ~116 chars, padded to 200)",
    )


def downgrade() -> None:
    op.alter_column(
        "user_sessions",
        "refresh_token_hash",
        type_=sa.String(64),
        existing_type=sa.String(200),
        existing_nullable=False,
        comment="SHA-256 hex of the refresh token",
    )
