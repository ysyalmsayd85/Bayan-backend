"""Legacy table cleanup: deprecation comments + backfill migration script.

This migration:
1. Adds deprecation comments to legacy tables (users, users_profiles,
   banned_users, admins) so they are clearly identified.
2. Creates a ``scripts/migrate_legacy_tables.py`` script that can be run
   to backfill data from legacy tables into the new auth tables.

Legacy table column mapping:
  users            → user_accounts  (id: String(36) compatible)
  users_profiles   → user_profiles  (user_id: BigInteger vs String — needs cast)
  banned_users     → user_accounts.status = 'banned'
  admins           → user_roles with super_admin role

The migration is defensive: every statement runs inside its own savepoint so
a failure in one step (e.g. a missing legacy table/column) is logged and
skipped instead of aborting the surrounding transaction.
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

logger = logging.getLogger("alembic.migration.0032")

revision: str = "0032"
down_revision: str | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_DEFAULT_TENANT = "'00000000000000000000000000000000'"


def _escape_sql_literal(value: str) -> str:
    """Escape a value for inlining into SQL (single quotes doubled)."""
    return value.replace("'", "''")


_DEPRECATED_TABLES = {
    "users": "DEPRECATED — Legacy Telegram-linked user table. Use user_accounts instead.",
    "users_profiles": "DEPRECATED — Legacy Telegram profile table. Use user_profiles instead.",
    "banned_users": "DEPRECATED — Legacy ban tracking. Use user_accounts.status instead.",
    "admins": "DEPRECATED — Legacy admin table (BigInteger PK). Use user_roles with super_admin role instead.",
}


@contextlib.contextmanager
def _safe_step(conn: sa.Connection, label: str) -> object:
    """Run a body inside a SAVEPOINT so a failure never aborts the transaction."""
    try:
        with conn.begin_nested():
            yield
    except Exception as exc:
        logger.warning("Migration 0032: step '%s' failed and was skipped — %s", label, exc)


def _column_names(insp: sa.Inspector, table: str) -> set[str]:
    return {c["name"] for c in insp.get_columns(table)}


def _sanitize_orphaned_admins(conn: sa.Connection, insp: sa.Inspector) -> None:
    """Delete admins whose user_id matches no users.id / telegram_id / user_accounts.id.

    A legacy admins row whose user_id is an orphaned Telegram id (no matching
    user anywhere) would otherwise trigger a ForeignKeyViolation when its id is
    inserted into user_roles. Removing it up-front keeps the backfill clean.
    """
    tables = set(insp.get_table_names())
    if "admins" not in tables:
        return
    if "user_id" not in _column_names(insp, "admins"):
        return

    clauses: list[str] = []
    if "users" in tables:
        users_cols = _column_names(insp, "users")
        preds: list[str] = []
        if "id" in users_cols:
            preds.append("u.id = a.user_id::text")
        if "telegram_id" in users_cols:
            preds.append("u.telegram_id = a.user_id")
        if preds:
            clauses.append("NOT EXISTS (SELECT 1 FROM users u WHERE " + " OR ".join(preds) + ")")

    if "user_accounts" in tables:
        ua_cols = _column_names(insp, "user_accounts")
        if "id" in ua_cols:
            clauses.append("NOT EXISTS (SELECT 1 FROM user_accounts ua WHERE ua.id = a.user_id::text)")

    if not clauses:
        return

    result = conn.execute(sa.text("DELETE FROM admins a WHERE " + " AND ".join(clauses)))
    removed = result.rowcount or 0
    if removed:
        logger.warning("Migration 0032: removed %d orphaned admin row(s) with no matching user", removed)


def _backfill_user_accounts(conn: sa.Connection, insp: sa.Inspector) -> None:
    if "users" not in set(insp.get_table_names()):
        return
    users_cols = _column_names(insp, "users")
    ua_cols = _column_names(insp, "user_accounts")

    if "id" not in users_cols or "id" not in ua_cols:
        logger.warning("Migration 0032: cannot backfill user_accounts — id column missing")
        return

    insert_cols: list[str] = ["id"]
    select_cols: list[str] = ["u.id"]

    if "tenant_id" in ua_cols:
        insert_cols.append("tenant_id")
        if "tenant_id" in users_cols:
            select_cols.append(f"COALESCE(u.tenant_id, {_DEFAULT_TENANT})")
        else:
            select_cols.append(_DEFAULT_TENANT)

    if "display_name" in ua_cols:
        insert_cols.append("display_name")
        name_sources = [c for c in ("full_name", "username") if c in users_cols]
        if name_sources:
            select_cols.append("COALESCE(" + ", ".join(f"u.{c}" for c in name_sources) + ", '')")
        else:
            select_cols.append("''")

    if "email" in ua_cols:
        insert_cols.append("email")
        select_cols.append("u.email" if "email" in users_cols else "NULL")

    if "status" in ua_cols:
        insert_cols.append("status")
        select_cols.append("'active'")

    if "created_at" in ua_cols:
        insert_cols.append("created_at")
        select_cols.append("u.created_at" if "created_at" in users_cols else "NOW()")

    if "updated_at" in ua_cols:
        insert_cols.append("updated_at")
        select_cols.append("u.updated_at" if "updated_at" in users_cols else "NOW()")

    conn.execute(
        sa.text(
            "INSERT INTO user_accounts (" + ", ".join(insert_cols) + ")\n"
            "SELECT " + ", ".join(select_cols) + "\n"
            "FROM users u\n"
            "WHERE NOT EXISTS (SELECT 1 FROM user_accounts ua WHERE ua.id = u.id)\n"
            "ON CONFLICT DO NOTHING"
        )
    )


def _backfill_user_profiles(conn: sa.Connection, insp: sa.Inspector) -> None:
    tables = set(insp.get_table_names())
    if "users_profiles" not in tables or "users" not in tables or "user_profiles" not in tables:
        return
    up_cols = _column_names(insp, "users_profiles")
    profile_cols = _column_names(insp, "user_profiles")

    if "user_id" not in profile_cols:
        return

    insert_cols: list[str] = ["user_id"]
    select_cols: list[str] = ["u.id"]

    if "display_name" in profile_cols:
        insert_cols.append("display_name")
        first_name = "COALESCE(up.first_name, '')" if "first_name" in up_cols else "''"
        last_name = "COALESCE(up.last_name, '')" if "last_name" in up_cols else "''"
        select_cols.append(f"{first_name} || ' ' || {last_name}")

    if "bio" in profile_cols:
        insert_cols.append("bio")
        select_cols.append("NULL")

    if "tenant_id" in profile_cols:
        insert_cols.append("tenant_id")
        if "tenant_id" in up_cols:
            select_cols.append(f"COALESCE(up.tenant_id, {_DEFAULT_TENANT})")
        else:
            select_cols.append(_DEFAULT_TENANT)

    if "created_at" in profile_cols:
        insert_cols.append("created_at")
        select_cols.append("COALESCE(up.joined_at, NOW())" if "joined_at" in up_cols else "NOW()")

    if "updated_at" in profile_cols:
        insert_cols.append("updated_at")
        select_cols.append("COALESCE(up.last_seen_at, NOW())" if "last_seen_at" in up_cols else "NOW()")

    conn.execute(
        sa.text(
            "INSERT INTO user_profiles (" + ", ".join(insert_cols) + ")\n"
            "SELECT " + ", ".join(select_cols) + "\n"
            "FROM users_profiles up\n"
            "JOIN users u ON u.id = up.user_id::text\n"
            "WHERE NOT EXISTS (SELECT 1 FROM user_profiles up2 WHERE up2.user_id = u.id)\n"
            "ON CONFLICT (user_id) DO NOTHING"
        )
    )


def _mark_banned_users(conn: sa.Connection, insp: sa.Inspector) -> None:
    tables = set(insp.get_table_names())
    if "banned_users" not in tables:
        return
    if "user_id" not in _column_names(insp, "banned_users"):
        return
    if "status" not in _column_names(insp, "user_accounts"):
        return

    conn.execute(
        sa.text(
            "UPDATE user_accounts\n"
            "SET status = 'banned'\n"
            "WHERE id IN (SELECT bu.user_id::text FROM banned_users bu)\n"
            "AND status != 'banned'"
        )
    )


def _seed_super_admin(conn: sa.Connection, insp: sa.Inspector) -> None:
    tables = set(insp.get_table_names())
    if "roles" not in tables:
        return
    if "slug" not in _column_names(insp, "roles"):
        return

    conn.execute(
        sa.text(
            "INSERT INTO roles (name, slug, description, is_system_role)\n"
            "VALUES ('Super Admin', 'super_admin', 'Full system access', true)\n"
            "ON CONFLICT (slug) DO NOTHING"
        )
    )


def _assign_admin_roles(conn: sa.Connection, insp: sa.Inspector) -> None:
    tables = set(insp.get_table_names())
    if not {"admins", "user_roles", "roles"}.issubset(tables):
        return
    admins_cols = _column_names(insp, "admins")
    user_roles_cols = _column_names(insp, "user_roles")
    if "user_id" not in admins_cols:
        return
    if "role_id" not in user_roles_cols:
        return

    conn.execute(
        sa.text(
            "INSERT INTO user_roles (user_id, role_id)\n"
            "SELECT\n"
            "    a.user_id::text,\n"
            "    r.id\n"
            "FROM admins a\n"
            "CROSS JOIN roles r\n"
            "WHERE r.slug = 'super_admin'\n"
            "AND NOT EXISTS (\n"
            "    SELECT 1 FROM user_roles ur\n"
            "    WHERE ur.user_id = a.user_id::text AND ur.role_id = r.id\n"
            ")\n"
            "ON CONFLICT DO NOTHING"
        )
    )


def upgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    tables = set(insp.get_table_names())

    # ── 1. Add deprecation comments ────────────────────────────────────────
    for table, comment in _DEPRECATED_TABLES.items():
        if table not in tables:
            continue
        with _safe_step(conn, f"comment {table}"):
            conn.execute(sa.text(f"COMMENT ON TABLE {table} IS '{_escape_sql_literal(comment)}'"))

    # ── 2. Sanitize orphaned admins before backfill ────────────────────────
    # Removes admins whose user_id resolves to no users / user_accounts entry,
    # so the user_roles backfill below cannot hit a FK violation.
    with _safe_step(conn, "sanitize orphaned admins"):
        _sanitize_orphaned_admins(conn, insp)

    # ── 3. Backfill user_accounts from legacy users ────────────────────────
    with _safe_step(conn, "backfill user_accounts"):
        _backfill_user_accounts(conn, insp)

    # ── 4. Backfill user_profiles from legacy users_profiles ───────────────
    with _safe_step(conn, "backfill user_profiles"):
        _backfill_user_profiles(conn, insp)

    # ── 5. Mark banned users in user_accounts ──────────────────────────────
    with _safe_step(conn, "mark banned users"):
        _mark_banned_users(conn, insp)

    # ── 6. Ensure super_admin role exists and assign to legacy admins ──────
    with _safe_step(conn, "seed super_admin role"):
        _seed_super_admin(conn, insp)

    with _safe_step(conn, "assign admin roles"):
        _assign_admin_roles(conn, insp)


def downgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    tables = set(insp.get_table_names())

    # Remove deprecation comments
    for table in _DEPRECATED_TABLES:
        if table not in tables:
            continue
        with _safe_step(conn, f"uncomment {table}"):
            conn.execute(sa.text(f"COMMENT ON TABLE {table} IS NULL"))

    # Note: Data backfill is not reversed — it's idempotent and safe.
