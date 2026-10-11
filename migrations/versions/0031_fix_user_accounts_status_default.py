"""Fix user_accounts.status default to match model (unverified, not active).

The original migration 0002 set server_default="active", but the auth model
was updated to default to "unverified" for new registrations. This migration
aligns the database column default with the model.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "user_accounts",
        "status",
        server_default="unverified",
    )


def downgrade() -> None:
    op.alter_column(
        "user_accounts",
        "status",
        server_default="active",
    )
