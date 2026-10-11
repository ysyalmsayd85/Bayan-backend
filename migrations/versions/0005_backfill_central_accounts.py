"""Data migration: backfill central accounts from legacy users table.

BAYAN AUTH MIGRATION — Phase 11, Batch 11.A
────────────────────────────────────────────
For every row in the legacy ``users`` table NOT yet present in
``user_accounts``, creates:
  - A ``user_accounts`` row (mapping ``full_name`` → ``display_name``).
  - A ``user_identities`` row with ``provider='telegram'``.
  - A ``user_roles`` row with the default ``'user'`` role.

Idempotent — skipped rows that already exist.

FIX: Gracefully handles the case where the legacy ``users`` table
does not exist (e.g. fresh install with only auth tables).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

logger = logging.getLogger("alembic.migration.0005")

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _legacy_users_table_exists(conn: sa.Connection) -> bool:
    """Check if the legacy ``users`` table exists before attempting backfill."""
    result = conn.execute(sa.text("SELECT EXISTS (SELECT FROM information_schema.tables WHERE table_name = 'users')"))
    return result.scalar() or False


def upgrade() -> None:
    conn = op.get_bind()

    if not _legacy_users_table_exists(conn):
        # No legacy table to backfill from — skip silently.
        return

    # Ensure the default 'user' role exists
    conn.execute(
        sa.text(
            "INSERT INTO roles (name, slug, description, is_system_role) "
            "VALUES ('User', 'user', 'Default role for all authenticated users.', true) "
            "ON CONFLICT (slug) DO NOTHING"
        )
    )

    user_role = conn.execute(sa.text("SELECT id FROM roles WHERE slug = 'user'")).scalar()

    # Backfill user_accounts from legacy users
    conn.execute(
        sa.text(
            """
            INSERT INTO user_accounts (id, display_name, status, language, created_at, updated_at)
            SELECT
                u.id,
                COALESCE(u.full_name, u.username, ''),
                'active',
                'ar',
                u.created_at,
                u.updated_at
            FROM users u
            WHERE NOT EXISTS (
                SELECT 1 FROM user_accounts ua WHERE ua.id = u.id
            )
            """
        )
    )

    # Backfill user_identities from legacy users (telegram provider)
    # FIX: ``provider_identity`` is NOT NULL (migration 0002).  Legacy users
    # with a NULL ``telegram_id`` cannot produce a telegram identity, so they
    # are excluded — otherwise the single INSERT fails on the first NULL row
    # and aborts the whole backfill, stranding later rows.
    conn.execute(
        sa.text(
            """
            INSERT INTO user_identities (id, user_id, provider, provider_identity, is_verified, created_at)
            SELECT
                gen_random_uuid()::text,
                u.id,
                'telegram',
                u.telegram_id::text,
                true,
                u.created_at
            FROM users u
            WHERE u.telegram_id IS NOT NULL
              AND NOT EXISTS (
                SELECT 1 FROM user_identities ui
                WHERE ui.provider = 'telegram'
                  AND ui.provider_identity = u.telegram_id::text
              )
            """
        )
    )

    # Assign default 'user' role
    if user_role is None:
        # Fail loudly rather than silently leaving backfilled accounts
        # without any role (referential-order defect in the original path).
        raise RuntimeError(
            "Migration 0005: default 'user' role could not be resolved from "
            "'roles' table; cannot assign roles during central-account backfill."
        )

    conn.execute(
        sa.text(
            """
            INSERT INTO user_roles (user_id, role_id)
            SELECT ua.id, :role_id
            FROM user_accounts ua
            WHERE NOT EXISTS (
                SELECT 1 FROM user_roles ur
                WHERE ur.user_id = ua.id AND ur.role_id = :role_id2
            )
            """
        ),
        {"role_id": user_role, "role_id2": user_role},
    )


def downgrade() -> None:
    """Reverse the data migration — remove backfilled rows.

    Only removes rows that were created by the upgrade (rows linked
    to legacy ``users`` entries).  Does NOT remove accounts created
    by the auth system itself.
    """
    conn = op.get_bind()

    if not _legacy_users_table_exists(conn):
        return

    conn.execute(sa.text("DELETE FROM user_roles ur USING users u WHERE ur.user_id = u.id"))
    conn.execute(
        sa.text("DELETE FROM user_identities ui USING users u WHERE ui.user_id = u.id AND ui.provider = 'telegram'")
    )
    conn.execute(sa.text("DELETE FROM user_accounts ua USING users u WHERE ua.id = u.id"))
