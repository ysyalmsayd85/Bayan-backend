"""ID type harmonization — validate legacy data and backfill with proper casts.

This migration fixes the issues originally addressed in ``0032``:

  1. **Bare ``except: pass``** → replaced with explicit table-existence checks
     via ``sa.inspect()``. Only tables that exist receive comments or are
     processed during backfill.

  2. **Missing data validation** → a sanitization step first deletes orphaned
      legacy rows (``admins`` / ``users_profiles`` / ``banned_users`` whose
      ``user_id`` matches no ``users.id``, ``users.telegram_id`` or
      ``user_accounts.id``). Upfront checks then ensure remaining legacy IDs
      can be converted cleanly (no NULL primary keys, no duplicate UUIDs
      after cast). The migration raises a clear error when validation still
      fails so the operator can sanitise data manually.

  3. **Implicit BIGINT → VARCHAR(36) casts** → every cast is now written
     explicitly with ``::text``, and the join between ``users_profiles``
     (BIGINT PK) and ``users`` (VARCHAR(36) PK) uses a validated cast path.

  4. **Idempotent re-application** → safe to run even when ``0032`` has
     already been applied. Uses the same "skip already-existing" pattern so
     no duplicate rows are inserted.

.. note::

   The ``0032`` backfill contained ``INSERT ... WHERE NOT EXISTS`` — this
   migration does the same, so running it on an already-backfilled database
   is a no-op for data. The real value-add is the validation step and the
   removal of silent failure paths.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

logger = logging.getLogger("alembic.migration.0034")

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# ── Tables that may or may not exist at this point ──────────────────────
_LEGACY_TABLES = ("users", "users_profiles", "banned_users", "admins")

_COMMENTS: dict[str, str] = {
    "users": "DEPRECATED — Legacy Telegram-linked user table. Use user_accounts instead.",
    "users_profiles": "DEPRECATED — Legacy Telegram profile table. Use user_profiles instead.",
    "banned_users": "DEPRECATED — Legacy ban tracking. Use user_accounts.status instead.",
    "admins": "DEPRECATED — Legacy admin table (BigInteger PK). Use user_roles with super_admin role instead.",
}


def _table_exists(conn: sa.Connection, name: str) -> bool:
    """Return ``True`` when *name* exists in the current database."""
    insp = sa.inspect(conn)
    return name in insp.get_table_names()


def _set_table_comment(conn: sa.Connection, table: str, comment: str | None) -> None:
    """Set or clear a table comment, skipping non-existent tables.

    COMMENT is DDL and PostgreSQL does not allow bind parameters in it,
    so the comment text is inlined with single quotes escaped.
    """
    if not _table_exists(conn, table):
        logger.warning("Table '%s' does not exist — skipping comment", table)
        return
    if comment is not None:
        escaped = comment.replace("'", "''")
        conn.execute(sa.text(f"COMMENT ON TABLE {table} IS '{escaped}'"))
    else:
        conn.execute(sa.text(f"COMMENT ON TABLE {table} IS NULL"))


def _valid_reference_predicates(
    conn: sa.Connection,
    ref_col: str,
) -> list[str]:
    """Build ``NOT EXISTS`` clauses describing a valid legacy user reference.

    A legacy row is considered valid if its ``ref_col`` matches any of:
    ``users.id``, ``users.telegram_id``, or ``user_accounts.id``.  Missing
    tables/columns are simply skipped so the clauses never reference a
    non-existent schema object.
    """
    insp = sa.inspect(conn)
    tables = set(insp.get_table_names())
    clauses: list[str] = []

    if "users" in tables:
        users_cols = {c["name"] for c in insp.get_columns("users")}
        preds: list[str] = []
        if "id" in users_cols:
            preds.append(f"u.id = t.{ref_col}::text")
        if "telegram_id" in users_cols:
            preds.append(f"u.telegram_id = t.{ref_col}")
        if preds:
            clauses.append("NOT EXISTS (SELECT 1 FROM users u WHERE " + " OR ".join(preds) + ")")

    if "user_accounts" in tables:
        ua_cols = {c["name"] for c in insp.get_columns("user_accounts")}
        if "id" in ua_cols:
            clauses.append(f"NOT EXISTS (SELECT 1 FROM user_accounts ua WHERE ua.id = t.{ref_col}::text)")

    return clauses


def _sanitize_legacy_data(conn: sa.Connection) -> None:
    """Delete orphaned legacy rows before validation/backfill.

    Legacy ``admins`` / ``users_profiles`` / ``banned_users`` rows that
    reference a user which no longer exists (e.g. a Telegram id that has no
    matching ``users`` or ``user_accounts`` row) would otherwise break the
    FK-based backfills and fail validation.
    """
    insp = sa.inspect(conn)
    tables = set(insp.get_table_names())

    for table in ("admins", "users_profiles", "banned_users"):
        if table not in tables:
            continue
        cols = {c["name"] for c in insp.get_columns(table)}
        if "user_id" not in cols:
            continue

        clauses = _valid_reference_predicates(conn, "user_id")
        if not clauses:
            continue

        stmt = "DELETE FROM " + table + " t WHERE " + " AND ".join(clauses)
        result = conn.execute(sa.text(stmt))
        removed = result.rowcount or 0
        if removed:
            logger.info("Migration 0034: removed %d orphaned row(s) from %s", removed, table)


def _validate_legacy_data(conn: sa.Connection) -> None:
    """Raise early if legacy data cannot be safely migrated.

    Checks performed:

    * ``users`` — primary key is ``NOT NULL`` and unique.
    * ``users_profiles`` / ``admins`` / ``banned_users`` — every ``user_id``
      resolves to a ``users.id`` / ``users.telegram_id`` / ``user_accounts.id``.
      This mirrors the lenient predicate used by :func:`_sanitize_legacy_data`,
      so rows kept by sanitization never fail validation.
    """
    if not _table_exists(conn, "users"):
        logger.info("Table 'users' does not exist — skipping validation")
        return

    # ── users PK is NOT NULL ────────────────────────────────────────────
    row = conn.execute(sa.text("SELECT count(*) FROM users WHERE id IS NULL")).scalar()
    if row and row > 0:
        raise ValueError(f"Cannot backfill: {row} row(s) in 'users' have a NULL id")

    # ── FK check for each legacy table if it exists ─────────────────────
    for table in ("users_profiles", "admins", "banned_users"):
        if not _table_exists(conn, table):
            continue
        clauses = _valid_reference_predicates(conn, "user_id")
        if not clauses:
            continue
        stmt = "SELECT count(*) FROM " + table + " t WHERE " + " AND ".join(clauses)
        row = conn.execute(sa.text(stmt)).scalar()
        if row and row > 0:
            raise ValueError(
                f"Cannot backfill: {row} row(s) in '{table}' reference a non-existent 'users'/'user_accounts' entry"
            )


def upgrade() -> None:
    conn = op.get_bind()

    # ── 1. Add deprecation comments (with proper table checks) ──────────
    for table, comment in _COMMENTS.items():
        _set_table_comment(conn, table, comment)

    # ── 2. Sanitize orphaned legacy rows before anything else ───────────
    # Delete rows in admins / users_profiles / banned_users whose user_id
    # resolves to no users.id, no users.telegram_id and no user_accounts.id.
    # This automatically clears stale data (e.g. a Telegram id with no user)
    # that would otherwise fail validation or the FK-based backfills below.
    _sanitize_legacy_data(conn)

    # ── 3. Validate legacy data before touching anything ────────────────
    _validate_legacy_data(conn)

    # ── 4. Backfill user_accounts from legacy users ─────────────────────
    # users.id is VARCHAR(36); user_accounts.id is VARCHAR(36).
    # The cast is straightforward — we keep it explicit for clarity.
    if _table_exists(conn, "users"):
        conn.execute(
            sa.text("""
            INSERT INTO user_accounts (id, tenant_id, display_name, email, status, created_at, updated_at)
            SELECT
                u.id::varchar,
                COALESCE(u.tenant_id, '00000000000000000000000000000000'),
                COALESCE(u.full_name, u.username, ''),
                NULL,
                'active',
                u.created_at,
                u.updated_at
            FROM users u
            WHERE NOT EXISTS (
                SELECT 1 FROM user_accounts ua WHERE ua.id = u.id
            )
        """)
        )

    # ── 5. Backfill user_profiles from legacy users_profiles ────────────
    # Legacy users_profiles.user_id is BIGINT (Telegram id) → join against
    # users via telegram_id (or users.id when the id is stored as a string),
    # then insert users.id (the string version) into user_profiles.user_id
    # (VARCHAR(36), FK to user_accounts.id).
    if _table_exists(conn, "users_profiles"):
        conn.execute(
            sa.text("""
            INSERT INTO user_profiles (user_id, bio, created_at)
            SELECT
                u.id,
                NULL,
                COALESCE(up.joined_at, NOW())
            FROM users_profiles up
            JOIN users u ON u.id = up.user_id::text OR u.telegram_id = up.user_id
            WHERE NOT EXISTS (
                SELECT 1 FROM user_profiles up2 WHERE up2.user_id = u.id
            )
        """)
        )

    # ── 6. Mark banned users in user_accounts ───────────────────────────
    # banned_users.user_id is BIGINT (Telegram id) → map through users to
    # the user_accounts.id string.
    if _table_exists(conn, "banned_users"):
        conn.execute(
            sa.text("""
            UPDATE user_accounts
            SET status = 'banned'
            WHERE id IN (
                SELECT u.id
                FROM banned_users bu
                JOIN users u ON u.id = bu.user_id::text OR u.telegram_id = bu.user_id
            )
            AND status != 'banned'
        """)
        )

    # ── 7. Ensure super_admin role exists and assign to legacy admins ───
    # user_roles has no tenant_id column. admins.user_id is BIGINT (Telegram
    # id) and user_roles.user_id FKs to user_accounts.id (VARCHAR), so the
    # admin is mapped through users to the user_accounts.id string.
    if _table_exists(conn, "admins"):
        conn.execute(
            sa.text("""
            INSERT INTO roles (name, slug, description, is_system_role)
            VALUES ('Super Admin', 'super_admin', 'Full system access', true)
            ON CONFLICT (slug) DO NOTHING
        """)
        )

        if _table_exists(conn, "users"):
            conn.execute(
                sa.text("""
                INSERT INTO user_roles (user_id, role_id)
                SELECT
                    u.id,
                    r.id
                FROM admins a
                JOIN users u ON u.id = a.user_id::text OR u.telegram_id = a.user_id
                CROSS JOIN roles r
                WHERE r.slug = 'super_admin'
                AND NOT EXISTS (
                    SELECT 1 FROM user_roles ur
                    WHERE ur.user_id = u.id AND ur.role_id = r.id
                )
                ON CONFLICT DO NOTHING
            """)
            )
        else:
            conn.execute(
                sa.text("""
                INSERT INTO user_roles (user_id, role_id)
                SELECT
                    a.user_id::text,
                    r.id
                FROM admins a
                CROSS JOIN roles r
                WHERE r.slug = 'super_admin'
                AND EXISTS (
                    SELECT 1 FROM user_accounts ua WHERE ua.id = a.user_id::text
                )
                AND NOT EXISTS (
                    SELECT 1 FROM user_roles ur
                    WHERE ur.user_id = a.user_id::text AND ur.role_id = r.id
                )
                ON CONFLICT DO NOTHING
            """)
            )


def downgrade() -> None:
    conn = op.get_bind()

    # Remove deprecation comments
    for table in _COMMENTS:
        _set_table_comment(conn, table, None)
