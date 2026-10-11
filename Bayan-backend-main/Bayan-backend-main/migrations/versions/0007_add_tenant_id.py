"""Add tenant_id column to all Alembic-managed auth tables.

SAAS TRANSFORMATION — Phase 1, S2
──────────────────────────────────
Adds ``tenant_id`` to every auth table managed by Alembic.  Existing
rows receive the ``_default`` tenant UUID (all zeros) as the default
value.

Tables affected:
  - user_accounts
  - user_profiles
  - user_identities
  - user_sessions
  - login_events
  - roles
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.engine.reflection import Inspector

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DEFAULT_TENANT = "00000000000000000000000000000000"


def upgrade() -> None:
    _add_tenant_column("user_accounts")
    _add_tenant_column("user_profiles")
    _add_tenant_column("user_identities")
    _add_tenant_column("user_sessions")
    _add_tenant_column("login_events")
    _add_tenant_column("roles")


def downgrade() -> None:
    _drop_tenant_column("user_accounts")
    _drop_tenant_column("user_profiles")
    _drop_tenant_column("user_identities")
    _drop_tenant_column("user_sessions")
    _drop_tenant_column("login_events")
    _drop_tenant_column("roles")


def _add_tenant_column(table: str) -> None:
    inspector = Inspector.from_engine(op.get_bind())
    columns = [c["name"] for c in inspector.get_columns(table)]

    if "tenant_id" not in columns:
        op.add_column(
            table,
            sa.Column(
                "tenant_id",
                sa.String(36),
                server_default=DEFAULT_TENANT,
                nullable=False,
                comment="TenantId — SAAS Phase 1, S2",
            ),
        )
    op.create_index(f"idx_{table}_tenant_id", table, ["tenant_id"], if_not_exists=True)


def _drop_tenant_column(table: str) -> None:
    inspector = Inspector.from_engine(op.get_bind())
    columns = [c["name"] for c in inspector.get_columns(table)]

    if "tenant_id" in columns:
        op.drop_index(f"idx_{table}_tenant_id", table_name=table)
        op.drop_column(table, "tenant_id")
