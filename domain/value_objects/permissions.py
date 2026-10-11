"""Value object for admin permissions.

domain/value_objects/permissions.py
─────────────────────────────────────────────────────────────
Only stdlib: enum, typing

PHASE 2 ADDITION — Critical C-6
───────────────────────────────
Added the ``Permission.from_dict()`` classmethod.  Phase 8's
``postgres_admin_repo._jsonb_to_permissions`` calls it explicitly
# (see ``postgres_admin_repo.py:116`` in the audit), but the method did
# not exist on this enum, surfacing as Mypy --strict
# ``"type[Permission]" has no attribute "from_dict"`` — one of the last
# remaining C-6 sites.
#
# Centralising the JSONB-shape ↔ frozenset conversion here keeps the
# adapter layer free of domain knowledge: the JSONB document shape
# ``{"can_upload": true, ...}`` is a serialisation detail of the value
# object, not of the repository.
#
# DC-Cluster 7 NOTE
# ─────────────────
# Every member (``CAN_MANAGE_BOOKS``, ``CAN_MANAGE_USERS``, ``CAN_BROADCAST``,
# ``CAN_VIEW_STATS``, ``CAN_MANAGE_ADMINS``, ``CAN_UPLOAD``) is flagged
# unused by Vulture — but they ARE consumed at the persistence boundary
# (``_permissions_to_jsonb`` in ``postgres_admin_repo``) and at the
# admin permission-check sites in Phase 7.  All members retained verbatim.
# ─────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import logging
from enum import Enum, unique
from typing import Any

__all__ = ["Permission"]

logger = logging.getLogger(__name__)


@unique
class Permission(Enum):
    """Catalog of all fine-grained permissions that can be granted to an Admin.

    Source of truth: legacy ``AVAILABLE_PERMISSIONS`` list + admin
    ``permissions`` JSONB column in the ``admins`` table, plus Phase-5
    fix C-A6.

    CAN_MANAGE_BOOKS   — add / edit / delete books and fulfil requests
    CAN_MANAGE_USERS   — ban / unban users, view user profiles
    CAN_BROADCAST      — send broadcast messages to all users
    CAN_VIEW_STATS     — view admin dashboard statistics
    CAN_MANAGE_ADMINS  — add / remove sub-admins, change permissions
    CAN_UPLOAD         — upload book files directly (Phase-5 C-A6)
    """

    # ── Legacy permissions ────────────────────────────────────
    CAN_MANAGE_BOOKS = "can_manage_books"
    CAN_MANAGE_USERS = "can_manage_users"
    CAN_BROADCAST = "can_broadcast"
    CAN_VIEW_STATS = "can_view_stats"
    CAN_MANAGE_ADMINS = "can_manage_admins"
    CAN_UPLOAD = "can_upload"  # C-A6 — Phase 5

    # ── Auth / RBAC permissions (BAYAN AUTH MIGRATION) ───────
    CAN_MANAGE_ROLES = "can_manage_roles"
    CAN_VIEW_AUDIT_LOG = "can_view_audit_log"
    CAN_MANAGE_IDENTITIES = "can_manage_identities"
    CAN_MANAGE_SESSIONS = "can_manage_sessions"

    # ── RBAC dot-notation permissions (seeded in seed_rbac.py) ─
    BOOK_SEARCH = "book.search"
    BOOK_VIEW = "book.view"
    BOOK_DOWNLOAD = "book.download"
    BOOK_UPLOAD = "book.upload"
    BOOK_EDIT = "book.edit"
    BOOK_DELETE = "book.delete"
    BOOK_FULFILL = "book.fulfill"
    USER_VIEW = "user.view"
    USER_BAN = "user.ban"
    USER_MANAGE = "user.manage"
    CATEGORY_MANAGE = "category.manage"
    ADMIN_BROADCAST = "admin.broadcast"
    ADMIN_STATS = "admin.stats"
    ADMIN_AUDIT = "admin.audit"
    ROLE_MANAGE = "role.manage"
    PERMISSION_ASSIGN = "permission.assign"
    ADMIN_USERS = "admin.users"
    ADMIN_BOOKS = "admin.books"
    ADMIN_REQUESTS = "admin.requests"
    ADMIN_SETTINGS = "admin.settings"
    ADMIN_BACKUP = "admin.backup"
    ADMIN_SYSTEM = "admin.system"
    ADMIN_BILLING = "admin.billing"
    ADMIN_MAINTENANCE = "admin.maintenance"
    ADMIN_MONITORING = "admin.monitoring"

    # ── Serialisation helpers ────────────────────────────────

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> frozenset[Permission]:
        """Deserialise a JSONB mapping into a frozenset of permissions.

        PHASE 2 — C-6 closer
        ────────────────────
        Behaviour rules:
          • Only keys whose value is *truthy* (Python truthiness) become
            members of the returned frozenset.  This matches the legacy
            JSONB shape where revoked permissions are stored as ``false``
            (or simply omitted) and granted permissions as ``true``.
          • Unknown / removed permission strings are SILENTLY SKIPPED with
            a WARNING log entry — the database may legitimately contain
            stale keys after a permission is renamed or retired, and we
            must not crash the admin pipeline because of historical data.
          • Non-dict input (``None``, ``str``, malformed types) is the
            adapter's responsibility — by the time this classmethod runs
            it MUST be a dict.  ``TypeError`` is raised otherwise so bugs
            surface loudly rather than silently producing an empty set.

        Parameters
        ----------
        ──────────
        raw:
            JSONB payload as parsed by the adapter (``json.loads`` output
            or ``asyncpg`` JSONB codec result).

        Returns
        -------
        ───────
        frozenset[Permission]
            The set of granted permissions.  Empty when *raw* is ``{}`` or
            when no recognised keys carry a truthy value.

        Raises
        ------
        ──────
        TypeError
            If *raw* is not a ``dict``.

        Examples
        --------
        ────────
        >>> Permission.from_dict({"can_upload": True, "can_broadcast": False})
        frozenset({<Permission.CAN_UPLOAD: 'can_upload'>})
        >>> Permission.from_dict({})
        frozenset()
        >>> Permission.from_dict({"obsolete_perm": True, "can_upload": True})
        frozenset({<Permission.CAN_UPLOAD: 'can_upload'>})

        """
        if not isinstance(raw, dict):
            raise TypeError(f"Permission.from_dict() expects a dict, got {type(raw).__name__!r}")

        # Build a value → member lookup once; cheap because the enum is small.
        by_value: dict[str, Permission] = {p.value: p for p in cls}

        granted: set[Permission] = set()
        for key, val in raw.items():
            if not val:  # honour falsy values as revoked
                continue
            member = by_value.get(key)
            if member is None:
                logger.warning(
                    "[Permission.from_dict] Unknown permission key %r — skipped.",
                    key,
                )
                continue
            granted.add(member)

        return frozenset(granted)
