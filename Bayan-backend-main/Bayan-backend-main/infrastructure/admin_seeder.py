"""infrastructure/admin_seeder.py.

──────────────────────────────────────────────────────────────────────────────
Idempotent super-admin bootstrapper.

PURPOSE
───────
The `admins` table is the gate that protects every admin command and
callback in the bot.  Until at least one row exists with
`role='super_admin'` and `is_active=TRUE`, the `/admin` handler will
deny every request — *including the one from the legitimate operator
whose Telegram user-id is set in the ADMIN_ID env var*.

This module closes that gap.  On every boot of the bot or the worker,
`ensure_super_admin()` is invoked.  It:

  1. Reads the configured ADMIN_ID (Telegram user-id, integer).
  2. Looks up the row in `admins`.
  3. If it does not exist → INSERTs a new super-admin row.
  4. If it exists but is deactivated or holds a lower role → re-elevates
     it (UPDATE role='super_admin', is_active=TRUE).
  5. If it already matches the desired state → no-op.

This is safe to call on every startup — it is a true upsert with no
side-effects when the seed is already correct.

ARCHITECTURAL NOTES
───────────────────
* The seeder depends only on the `AdminRepo` port — no raw SQL, no
  direct database adapter imports.  The repository handles upsert semantics internally.
* `frozenset()` is passed for permissions because super-admins bypass
  permission checks via `Admin.is_super_admin` and never read the set.
* Logging level escalates by severity: INFO on no-op, INFO on initial
  create, WARNING on re-elevation (someone had downgraded or
  deactivated the operator, which is worth a paper trail).
"""

from __future__ import annotations

import logging

from application.ports.repositories.admin_repo import AdminRepo
from domain.entities.admin import Admin, AdminRole
from shared.constants import DEFAULT_TENANT_ID
from shared.ids import UserId
from shared.result import Err, Ok
from shared.time_utils import utc_now

__all__ = ["ensure_super_admin"]

logger = logging.getLogger(__name__)


async def ensure_super_admin(
    admin_repo: AdminRepo,
    admin_id: int,
    username: str | None = None,
    full_name: str | None = None,
) -> None:
    """Guarantee that ``admin_id`` exists in the ``admins`` table as an.

    active super-admin.

    Safe to call on every process startup.

    Parameters
    ----------
    ──────────
    admin_repo:
        Concrete ``AdminRepo`` adapter (e.g. ``SqlalchemyAdminRepo``).
    admin_id:
        Telegram user-id of the operator.  Must be a positive integer.
    username:
        Optional Telegram username for display in the admins table.
    full_name:
        Optional human-readable name for the row.

    Behaviour
    ─────────
    * Logs (and silently returns) on repo failure — DO NOT raise.  A
      failed seed must never crash the bot; the operator can still
      diagnose via logs.

    """
    if admin_id <= 0:
        logger.error(
            "[AdminSeeder] Refusing to seed: ADMIN_ID=%r is not a positive integer.",
            admin_id,
        )
        return

    user_id = UserId(str(admin_id))

    # ── Step 1: Look up the current row ──────────────────────────────────
    existing_result = await admin_repo.get_by_id(user_id)

    # ── Step 2a: Row exists — verify state, re-elevate if needed ─────────
    if isinstance(existing_result, Ok):
        existing: Admin = existing_result.unwrap()

        already_correct = existing.is_active and existing.role is AdminRole.SUPER_ADMIN
        if already_correct:
            logger.info(
                "[AdminSeeder] Super-admin user_id=%d already configured — no-op.",
                admin_id,
            )
            return

        # Re-elevate: preserve existing metadata, flip the role + active flag.
        updated = Admin(
            tenant_id=DEFAULT_TENANT_ID,
            user_id=user_id,
            username=username or existing.username,
            full_name=full_name or existing.full_name,
            role=AdminRole.SUPER_ADMIN,
            permissions=existing.permissions,
            added_by=existing.added_by,
            added_at=existing.added_at,
            is_active=True,
        )
        save_result = await admin_repo.save(updated)
        if isinstance(save_result, Err):
            logger.error(
                "[AdminSeeder] Failed to re-elevate user_id=%d to super-admin: %s",
                admin_id,
                save_result.unwrap_err(),
            )
            return

        logger.warning(
            "[AdminSeeder] ⚡ Re-elevated user_id=%d → active super-admin (was role=%s active=%s).",
            admin_id,
            existing.role.value if existing.role else "none",
            existing.is_active,
        )
        return

    # ── Step 2b: Row does not exist — create it ──────────────────────────
    new_admin = Admin(
        tenant_id=DEFAULT_TENANT_ID,
        user_id=user_id,
        username=username,
        full_name=full_name,
        role=AdminRole.SUPER_ADMIN,
        permissions=frozenset(),  # super-admins bypass permission checks
        added_by=None,  # bootstrap admin has no granter
        added_at=utc_now(),
        is_active=True,
    )

    save_result = await admin_repo.save(new_admin)
    if isinstance(save_result, Err):
        logger.error(
            "[AdminSeeder] Failed to create super-admin user_id=%d: %s",
            admin_id,
            save_result.unwrap_err(),
        )
        return

    logger.info(
        "[AdminSeeder] ✅ Created super-admin user_id=%d (username=%r, name=%r).",
        admin_id,
        username,
        full_name,
    )
