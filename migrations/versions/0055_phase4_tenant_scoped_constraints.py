"""Phase 4 — tenant-scoped unique constraints (R25/R26).

Multi-tenancy requires that "one row per <owner>" uniqueness is scoped to the
owning tenant, not global:

* ``achievements.key`` had a global unique (Postgres auto-name
  ``achievements_key_key``), so two tenants could never define the same
  achievement key → replaced by ``UNIQUE (tenant_id, key)``.
* ``user_identities (provider, provider_identity)`` was globally unique, so
  tenant B could not link the same Telegram/Google identity that tenant A
  already uses → replaced by ``UNIQUE (tenant_id, provider, provider_identity)``.
* ``daily_checkins (user_id, checkin_date)`` and
  ``user_downloads (user_id, book_id, device_id)`` were not tenant-scoped.
  The write paths now inject ``tenant_id`` (Phase 4, R25), so the OS-unique
  keys are widened to ``(tenant_id, ...)`` to keep collision semantics
  consistent with the other per-tenant rows.

All four replacements are strictly-widened keys of already-globally-unique
data, so no existing row can violate the new constraints.  Every statement is
guarded by introspection so the migration is a no-op on a database already
provisioned from ``neon_database.sql`` (which renders the final model shape).

Revision ID: 0055
Revises: 0054
Create Date: 2026-09-18
"""

from __future__ import annotations

import logging

import sqlalchemy as sa
from alembic import op

logger = logging.getLogger("alembic.migration.0055")

revision: str = "0055"
down_revision: str | None = "0054"
branch_labels: str | None = None
depends_on: str | None = None

DEFAULT_TENANT = "00000000000000000000000000000000"


def _unique_constraint_names(conn: sa.Connection, table: str) -> set[str]:
    insp = sa.inspect(conn)
    if table not in set(insp.get_table_names()):
        return set()
    return {uc["name"] for uc in insp.get_unique_constraints(table)}


def _drop_unique(conn: sa.Connection, table: str, name: str) -> None:
    if name in _unique_constraint_names(conn, table):
        op.drop_constraint(name, table, type_="unique")
        logger.info("[0055] Dropped unique constraint %s on %s.", name, table)


def _create_unique(conn: sa.Connection, table: str, name: str, cols: list[str]) -> None:
    if name in _unique_constraint_names(conn, table):
        return
    op.create_unique_constraint(name, table, cols)
    logger.info("[0055] Created unique constraint %s on %s (%s).", name, table, ", ".join(cols))


def upgrade() -> None:
    conn = op.get_bind()

    # R26 — achievements.key: global unique → (tenant_id, key).
    _drop_unique(conn, "achievements", "achievements_key_key")
    _create_unique(conn, "achievements", "uq_achievements_tenant_key", ["tenant_id", "key"])

    # R26 — user_identities: (provider, provider_identity) → (tenant_id, ...).
    _drop_unique(conn, "user_identities", "uq_identity_provider")
    _create_unique(conn, "user_identities", "uq_identity_provider", ["tenant_id", "provider", "provider_identity"])

    # R25 — daily_checkins: (user_id, checkin_date) → (tenant_id, ...).
    _drop_unique(conn, "daily_checkins", "uq_daily_checkins_user_date")
    _create_unique(conn, "daily_checkins", "uq_daily_checkins_user_date", ["tenant_id", "user_id", "checkin_date"])

    # R25 — user_downloads: (user_id, book_id, device_id) → (tenant_id, ...).
    _drop_unique(conn, "user_downloads", "uq_user_downloads_user_book_device")
    _create_unique(
        conn,
        "user_downloads",
        "uq_user_downloads_user_book_device",
        ["tenant_id", "user_id", "book_id", "device_id"],
    )

    # Backstop: never let NULL tenant_id rows slip into a partially-migrated DB.
    for table in ("achievements", "user_identities", "daily_checkins", "user_downloads"):
        if table not in set(sa.inspect(conn).get_table_names()):
            continue
        conn.execute(sa.text(f"UPDATE {table} SET tenant_id = '{DEFAULT_TENANT}' WHERE tenant_id IS NULL"))
    logger.info("[0055] Tenant-scoped uniqueness applied.")


def downgrade() -> None:
    conn = op.get_bind()

    _drop_unique(conn, "achievements", "uq_achievements_tenant_key")
    _create_unique(conn, "achievements", "achievements_key_key", ["key"])

    _drop_unique(conn, "user_identities", "uq_identity_provider")
    _create_unique(conn, "user_identities", "uq_identity_provider", ["provider", "provider_identity"])

    _drop_unique(conn, "daily_checkins", "uq_daily_checkins_user_date")
    _create_unique(conn, "daily_checkins", "uq_daily_checkins_user_date", ["user_id", "checkin_date"])

    _drop_unique(conn, "user_downloads", "uq_user_downloads_user_book_device")
    _create_unique(
        conn,
        "user_downloads",
        "uq_user_downloads_user_book_device",
        ["user_id", "book_id", "device_id"],
    )
    logger.info("[0055] downgrade complete.")
