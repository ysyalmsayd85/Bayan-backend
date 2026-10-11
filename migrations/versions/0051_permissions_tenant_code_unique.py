"""Fix permissions per-tenant uniqueness (Stage 2.11).

The ``permissions.code`` column had a global unique constraint (Postgres
default name ``permissions_code_key`` plus a redundant ``ix_permissions_code``
index from the ORM's ``unique=True, index=True``), preventing two tenants from
defining custom permissions with the same code.  This migration replaces the
global-unique index with a composite unique on ``(tenant_id, code)`` — mirroring
the F-13 ``uq_roles_tenant_slug`` pattern applied for ``roles.slug`` in 0046.

Revision ID: 0051
Revises: 0050
Create Date: 2026-09-11
"""

from __future__ import annotations

import logging

import sqlalchemy as sa
from alembic import op

logger = logging.getLogger("alembic.migration.0051")

revision: str = "0051"
down_revision: str = "0050"
branch_labels: str | None = None
depends_on: str | None = None


def _table_exists(bind, name: str) -> bool:
    insp = sa.inspect(bind)
    return name in insp.get_table_names()


def _drop_legacy_unique(conn: sa.Connection, table: str, name: str) -> None:
    """Drop a legacy unique artifact whether PostgreSQL stores it as a column
    ``UNIQUE`` constraint (auto-name ``<table>_<col>_key``) or as a standalone
    unique index (ORM ``unique=True, index=True`` → ``ix_<table>_<col>``).

    ``DROP INDEX`` fails with ``DependentObjectsStillExistError`` when the
    index backs a constraint, so the correct object kind is identified first.
    """
    if not _table_exists(conn, table):
        return
    insp = sa.inspect(conn)
    unique_constraints = {uc["name"] for uc in insp.get_unique_constraints(table)}
    indexes = {ix["name"] for ix in insp.get_indexes(table)}
    if name in unique_constraints:
        op.drop_constraint(name, table, type_="unique")
    elif name in indexes:
        op.drop_index(name, table_name=table, if_exists=True)


def upgrade() -> None:
    bind = op.get_bind()
    if not _table_exists(bind, "permissions"):
        return

    insp = sa.inspect(bind)
    permission_indexes = {ix["name"] for ix in insp.get_indexes("permissions")}
    if "uq_permissions_tenant_code" not in permission_indexes:
        # Drop the legacy global-unique index on code.  PostgreSQL auto-names
        # the unique constraint's backing index ``permissions_code_key``; the
        # ORM's ``unique=True, index=True`` also creates ``ix_permissions_code``.
        # All pre-existing rows share the system tenant, so the tenancy-scoped
        # unique index is created from the same, already-unique data.
        for legacy in ("permissions_code_key", "ix_permissions_code"):
            _drop_legacy_unique(bind, "permissions", legacy)
        op.execute(
            sa.text("CREATE UNIQUE INDEX IF NOT EXISTS uq_permissions_tenant_code ON permissions (tenant_id, code)")
        )
        logger.info("[0051] permissions.code unique index replaced by (tenant_id, code).")


def downgrade() -> None:
    bind = op.get_bind()
    if not _table_exists(bind, "permissions"):
        return
    _drop_legacy_unique(bind, "permissions", "uq_permissions_tenant_code")
    op.execute(sa.text("CREATE UNIQUE INDEX IF NOT EXISTS permissions_code_key ON permissions (code)"))
