"""Seed default RBAC roles and permissions.

BAYAN AUTH MIGRATION — Phase 3, Batch 3.C
──────────────────────────────────────────
Creates the system roles (super_admin, admin, moderator, uploader, user)
and their associated permissions.  Called from ``bootstrap.py`` at startup
and from ``alembic upgrade head`` via the data migration in 0004_rbac.

Idempotent — safe to run multiple times.
"""

from __future__ import annotations

import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

# System roles/permissions are seeded into the shared system tenant so every
# tenant sees them (``is_system_role=True``); the all-zero tenant id is the
# same value the server-default would produce.
DEFAULT_TENANT = "00000000000000000000000000000000"

# Fixed key for the transaction-scoped advisory lock that serialises concurrent
# seeding.  Chosen arbitrarily but stable so every process contends on the same
# lock; the value only needs to be unique within this application's keyspace.
_SEED_ADVISORY_LOCK_KEY = 0x5BA7A9E0D


async def _acquire_seed_lock(session: AsyncSession) -> None:
    """Serialise concurrent RBAC seeding on PostgreSQL.

    API workers, the bot and the worker all seed at boot.  Without a lock the
    ``DELETE``/re-insert of ``role_permissions`` in overlapping transactions can
    interleave and deadlock.  ``pg_advisory_xact_lock`` is released
    automatically when the surrounding transaction ends (commit/rollback below),
    so it cannot leak.  On non-PostgreSQL backends (e.g. SQLite in tests) this
    is a no-op.
    """
    try:
        dialect = session.get_bind().dialect.name
    except Exception:  # pragma: no cover — unbound session
        return
    if dialect != "postgresql":
        return
    await session.execute(
        text("SELECT pg_advisory_xact_lock(:key)"),
        {"key": _SEED_ADVISORY_LOCK_KEY},
    )


# ── Permission catalogue ──────────────────────────────────────────────────────

PERMISSION_DEFINITIONS: list[dict[str, str]] = [
    # ── Book management ───────────────────────────────────────────────────────
    {"code": "book.search", "description": "Search the book catalogue"},
    {"code": "book.view", "description": "View book details"},
    {"code": "book.download", "description": "Download a book file"},
    {"code": "book.upload", "description": "Upload a new book"},
    {"code": "book.edit", "description": "Edit book metadata"},
    {"code": "book.delete", "description": "Delete a book record"},
    {"code": "book.fulfill", "description": "Fulfill a book request"},
    # ── User management ──────────────────────────────────────────────────────
    {"code": "user.view", "description": "View user profiles"},
    {"code": "user.ban", "description": "Ban/unban users"},
    {"code": "user.manage", "description": "Manage user roles and permissions"},
    # ── Category management ───────────────────────────────────────────────────
    {"code": "category.manage", "description": "Create/edit/delete categories"},
    # ── Admin / system ────────────────────────────────────────────────────────
    {"code": "admin.broadcast", "description": "Send broadcast messages"},
    {"code": "admin.stats", "description": "View admin dashboard statistics"},
    {"code": "admin.audit", "description": "View audit log"},
    # ── RBAC management ───────────────────────────────────────────────────────
    {"code": "role.manage", "description": "Create/edit/delete roles"},
    {"code": "permission.assign", "description": "Assign permissions to roles"},
]

# ── Role definitions ──────────────────────────────────────────────────────────

ROLE_DEFINITIONS: list[dict] = [
    {
        "name": "Super Admin",
        "slug": "super_admin",
        "description": "Full system access — can manage all resources and admins.",
        "is_system_role": True,
        "permissions": [p["code"] for p in PERMISSION_DEFINITIONS],
    },
    {
        "name": "Admin",
        "slug": "admin",
        "description": "Administrative access — manage books, users, categories.",
        "is_system_role": True,
        "permissions": [
            "book.search",
            "book.view",
            "book.download",
            "book.upload",
            "book.edit",
            "book.delete",
            "book.fulfill",
            "user.view",
            "user.ban",
            "category.manage",
            "admin.stats",
            "admin.audit",
        ],
    },
    {
        "name": "Moderator",
        "slug": "moderator",
        "description": "Moderate books and user requests.",
        "is_system_role": True,
        "permissions": [
            "book.search",
            "book.view",
            "book.download",
            "book.edit",
            "book.fulfill",
            "user.view",
        ],
    },
    {
        "name": "Uploader",
        "slug": "uploader",
        "description": "Upload and manage their own books.",
        "is_system_role": True,
        "permissions": [
            "book.search",
            "book.view",
            "book.download",
            "book.upload",
        ],
    },
    {
        "name": "User",
        "slug": "user",
        "description": "Default role for all authenticated users.",
        "is_system_role": True,
        "permissions": [
            "book.search",
            "book.view",
            "book.download",
        ],
    },
]


async def seed_rbac(session: AsyncSession) -> list[dict]:
    """Insert or update all default RBAC data.

    Parameters
    ----------
    session:
        An async SQLAlchemy session bound to the target database.

    Returns
    -------
    list[dict]
        A list of dicts describing the inserted/updated roles with their
        ``slug`` and ``id`` for caller reference.

    Idempotent — rows are skipped if their slug/code already exists.
    """
    await _acquire_seed_lock(session)
    logger.info("[SeedRBAC] Seeding permissions …")
    inserted_permissions: dict[str, int] = {}

    for perm_def in PERMISSION_DEFINITIONS:
        result = await session.execute(
            text(
                "INSERT INTO permissions (tenant_id, code, description) "
                "VALUES (:tenant_id, :code, :description) "
                "ON CONFLICT (tenant_id, code) DO UPDATE SET description = EXCLUDED.description "
                "RETURNING id"
            ),
            {**perm_def, "tenant_id": DEFAULT_TENANT},
        )
        row = result.one()
        inserted_permissions[perm_def["code"]] = row[0]

    logger.info(
        "[SeedRBAC] %d permissions ready.",
        len(inserted_permissions),
    )

    logger.info("[SeedRBAC] Seeding roles …")
    seeded_roles: list[dict] = []

    for role_def in ROLE_DEFINITIONS:
        result = await session.execute(
            text(
                "INSERT INTO roles (name, slug, description, is_system_role) "
                "VALUES (:name, :slug, :description, :is_system_role) "
                "ON CONFLICT (tenant_id, slug) DO UPDATE SET "
                "  name        = EXCLUDED.name, "
                "  description = EXCLUDED.description "
                "RETURNING id"
            ),
            {
                "name": role_def["name"],
                "slug": role_def["slug"],
                "description": role_def["description"],
                "is_system_role": role_def["is_system_role"],
            },
        )
        row = result.one()
        role_id: int = row[0]
        seeded_roles.append({"slug": role_def["slug"], "id": role_id})

        # Clear existing role-permission associations and re-insert
        await session.execute(
            text("DELETE FROM role_permissions WHERE role_id = :role_id"),
            {"role_id": role_id},
        )
        for perm_code in role_def["permissions"]:
            perm_id = inserted_permissions.get(perm_code)
            if perm_id is not None:
                await session.execute(
                    text(
                        "INSERT INTO role_permissions (role_id, permission_id, tenant_id) "
                        "VALUES (:role_id, :perm_id, :tenant_id) "
                        "ON CONFLICT DO NOTHING"
                    ),
                    {"role_id": role_id, "perm_id": perm_id, "tenant_id": DEFAULT_TENANT},
                )

    await session.commit()
    logger.info("[SeedRBAC] %d roles seeded.", len(seeded_roles))
    return seeded_roles
