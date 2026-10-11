"""Create tenants table for multi-tenant support.

SAAS TRANSFORMATION — Phase 1, S1
──────────────────────────────────
Creates the ``tenants`` table in the ``public`` schema.  This is the root
table for the multi-tenant system — every tenant organisation gets a row
here and an isolated schema (``tenant_{slug}``) for their data.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    conn = op.get_bind()

    # The ``0001`` baseline bootstraps ``tenants`` from the ORM metadata (it is
    # an FK dependency of ``user_accounts``), so a fresh DB may already have the
    # table by the time this revision runs. ``if_not_exists`` on create_table
    # only guards the CREATE TABLE, not the inline unique/index DDL, so guard
    # the whole creation here and keep only the idempotent seed below.
    if not inspect(conn).has_table("tenants"):
        op.create_table(
            "tenants",
            sa.Column("id", sa.String(36), primary_key=True, comment="UUID-4 hex (TenantId)"),
            sa.Column("name", sa.String(255), nullable=False, comment="Organisation display name"),
            sa.Column(
                "slug",
                sa.String(100),
                unique=True,
                nullable=False,
                index=True,
                comment="Unique URL-safe identifier for schema namespacing",
            ),
            sa.Column(
                "tier", sa.String(20), server_default="free", nullable=False, comment="FREE | BASIC | PRO | ENTERPRISE"
            ),
            sa.Column(
                "status",
                sa.String(20),
                server_default="active",
                nullable=False,
                comment="ACTIVE | SUSPENDED | TRIAL_EXPIRED",
            ),
            sa.Column(
                "settings",
                postgresql.JSONB(),
                server_default="{}",
                nullable=True,
                comment="White-label config, feature flags, etc.",
            ),
            sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        )

    # Seed the default tenant for existing single-tenant data
    op.execute(
        sa.text(
            "INSERT INTO tenants (id, name, slug, tier, status, settings) "
            "VALUES ("
            "  '00000000000000000000000000000000', "
            "  'Default', "
            "  '_default', "
            "  'enterprise', "
            "  'active', "
            "  '{}'"
            ") "
            "ON CONFLICT (id) DO NOTHING"
        )
    )


def downgrade() -> None:
    op.drop_table("tenants")
