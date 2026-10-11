"""infrastructure/web_admin_seeder.py.

──────────────────────────────────────────────────────────────────────────────
Idempotent super-admin bootstrapper for email identities.

PURPOSE
───────
The Telegram admin seeder (admin_seeder.py) only elevates a single Telegram
identity from the ADMIN_ID env var.  Web accounts that log in via email have
NO path to become admin except manual API calls.  This module closes that gap
by replicating the same proven seeder pattern for email identities.

DESIGN
──────
* Reads SUPER_ADMIN_EMAILS (comma-separated list) from config.
* For each listed email: looks up the user account via UserRepo.get_by_email.
* Skips with INFO if no account exists.
* Skips with WARNING if the account exists but email_verified is False.
* Checks current roles via RoleRepo.get_user_role_slugs; logs INFO and
  continues (no-op) if super_admin is already present.
* Assigns super_admin role via RoleRepo.assign_role_to_user (reusing the
  existing RBAC port — no raw SQL).
* Logs a WARNING when re-elevating a previously downgraded account.
* NEVER crashes — all errors are logged and swallowed.

SECURITY INVARIANT
──────────────────
An account is ONLY elevated if its email is VERIFIED (email_verified = True).
This prevents anyone who simply registers a listed email from becoming admin
before verification.
"""

from __future__ import annotations

import logging

from application.ports.repositories.role_repo import RoleRepo
from application.ports.repositories.user_repo import UserRepo
from domain.entities.role import Role as RoleEntity
from shared.constants import DEFAULT_TENANT_ID
from shared.errors import AppError
from shared.ids import mk_role_id
from shared.result import Err, Ok

__all__ = ["ensure_super_admin_emails"]

logger = logging.getLogger(__name__)

_SYSTEM_TENANT_ID = DEFAULT_TENANT_ID

_SUPER_ADMIN_PERMISSIONS: list[str] = [
    "admin.stats",
    "admin.users",
    "admin.books",
    "admin.requests",
    "admin.audit",
    "admin.settings",
    "admin.backup",
    "admin.system",
    "admin.billing",
    "admin.maintenance",
    "admin.monitoring",
]


async def _resolve_super_admin_role(role_repo: RoleRepo) -> RoleEntity | None:
    """Look up the ``super_admin`` role, creating it on first run if needed.

    Also seeds the required RBAC permissions so that ``require_admin_any``
    (which checks for ``admin.stats``) grants access to users with this role.
    """
    role_result = await role_repo.get_by_slug("super_admin")
    if isinstance(role_result, Ok):
        role = role_result.unwrap()
        await _seed_permissions(role_repo, role.id)
        return role

    err = role_result.unwrap_err()
    if err is not AppError.NOT_FOUND:
        logger.error(
            "[WebAdminSeeder] Cannot resolve super_admin role — skipping all emails: %s",
            err,
        )
        return None

    # Role does not exist yet — seed it (idempotent, first-boot scenario).
    logger.warning("[WebAdminSeeder] super_admin role not found — creating it now.")
    new_role = RoleEntity(
        tenant_id=_SYSTEM_TENANT_ID,
        id=mk_role_id(1),
        name="Super Admin",
        slug="super_admin",
        description="System super-administrator — full access across all tenants.",
        is_system_role=True,
    )
    save_result = await role_repo.save(new_role)
    if isinstance(save_result, Err):
        logger.error(
            "[WebAdminSeeder] Failed to create super_admin role: %s",
            save_result.unwrap_err(),
        )
        return None

    # Re-fetch so the caller gets a fully-hydrated entity with server-generated fields
    role_result = await role_repo.get_by_slug("super_admin")
    if isinstance(role_result, Err):
        logger.error(
            "[WebAdminSeeder] super_admin role created but re-fetch failed: %s",
            role_result.unwrap_err(),
        )
        return None
    role = role_result.unwrap()

    await _seed_permissions(role_repo, role.id)
    return role


async def _seed_permissions(role_repo: RoleRepo, role_id: object) -> None:
    """Seed RBAC permissions for the super_admin role (idempotent)."""
    from shared.ids import RoleId

    result = await role_repo.seed_role_permissions(
        RoleId(int(str(role_id))),
        _SUPER_ADMIN_PERMISSIONS,
    )
    if isinstance(result, Err):
        logger.error(
            "[WebAdminSeeder] Failed to seed permissions for super_admin role: %s",
            result.unwrap_err(),
        )


async def ensure_super_admin_emails(
    user_repo: UserRepo,
    role_repo: RoleRepo,
    super_admin_emails: list[str],
) -> None:
    """Guarantee that every email in *super_admin_emails* has the super_admin role.

    Safe to call on every process startup and after email verification.

    Parameters
    ----------
    user_repo:
        Concrete ``UserRepo`` adapter for looking up users by email.
    role_repo:
        Concrete ``RoleRepo`` adapter for reading roles and assigning them.
    super_admin_emails:
        Normalised (lowercase, stripped) list of email addresses to elevate.

    Behaviour
    ---------
    * Auto-creates the ``super_admin`` role in the database if it does not
      yet exist (first-boot / fresh-migration scenario).
    * Logs (and silently returns) on any failure — NEVER raise.
    * Idempotent: if the user already has super_admin, logs INFO and returns.
    """
    if not super_admin_emails:
        return

    logger.info(
        "[WebAdminSeeder] Processing %d email(s) for super_admin elevation: %s",
        len(super_admin_emails),
        ", ".join(super_admin_emails),
    )

    # ── Step 1: Resolve the super_admin role (auto-seed if missing) ────────
    super_admin_role = await _resolve_super_admin_role(role_repo)
    if super_admin_role is None:
        return

    for email in super_admin_emails:
        await _elevate_single_email(user_repo, role_repo, email, super_admin_role)


async def _elevate_single_email(
    user_repo: UserRepo,
    role_repo: RoleRepo,
    email: str,
    super_admin_role: RoleEntity,
) -> None:
    """Process a single email address for super-admin elevation."""
    # ── Step 2a: Look up the user account ─────────────────────────────────
    user_result = await user_repo.get_by_email(email)
    if isinstance(user_result, Err):
        err = user_result.unwrap_err()
        if err is AppError.NOT_FOUND:
            logger.info(
                "[WebAdminSeeder] SKIP — no account found for email=%s (user has not registered yet).",
                email,
            )
            return
        logger.error(
            "[WebAdminSeeder] ERROR — failed to look up email=%s: %s",
            email,
            err,
        )
        return

    user = user_result.unwrap()

    # ── Step 2b: Security invariant — only elevate verified accounts ──────
    if not user.email_verified:
        logger.warning(
            "[WebAdminSeeder] SKIP — email=%s is NOT verified — "
            "cannot elevate to super_admin (security invariant: "
            "only verified emails may become admin).",
            email,
        )
        return

    # ── Step 2c: Check current roles (idempotent gate) ────────────────────
    roles_result = await role_repo.get_user_role_slugs(user.id)
    if isinstance(roles_result, Ok):
        existing_slugs = roles_result.unwrap()
        if "super_admin" in existing_slugs:
            logger.info(
                "[WebAdminSeeder] NO-OP — email=%s already has super_admin role assigned.",
                email,
            )
            return

    # ── Step 2d: Assign the role ──────────────────────────────────────────
    assign_result = await role_repo.assign_role_to_user(
        user.id,
        super_admin_role.id,
    )
    if isinstance(assign_result, Err):
        logger.error(
            "[WebAdminSeeder] ERROR — failed to assign super_admin role to email=%s: %s",
            email,
            assign_result.unwrap_err(),
        )
        return

    logger.warning(
        "[WebAdminSeeder] ELEVATED — email=%s has been granted super_admin role (user_id=%s).",
        email,
        user.id,
    )
