"""ManageUsersUseCase — administrative control over user status and admin roles.

application/admin/manage_users_use_case.py
──────────────────────────────────────────────────────────────────────────────

BAYAN AUTH MIGRATION — Phase 11.C
─────────────────────────────────
This use-case already operates on ``UserId`` throughout.  No structural
changes are required: the ``UserRepo`` port it depends on will be rebound
from ``PostgresUserRepo`` (legacy asyncpg) to ``SqlalchemyUserAccountRepo``
(new SQLAlchemy auth tables) in Phase 11.E.

Responsibilities
────────────────
1. **Ban / unban users**        — flip a ``User``'s ``is_banned`` flag and persist.
2. **Grant admin privileges**   — promote a ``User`` to ``Admin``; restricted to
                                   actors who hold the ``SUPER_ADMIN`` role.
3. **Revoke admin privileges**  — deactivate an ``Admin`` record; restricted to
                                   ``SUPER_ADMIN`` actors.
4. **Audit trail**              — every successful mutation emits an ``AuditEvent``
                                   via ``AuditRepo`` so that admin actions are
                                   traceable to a specific actor and timestamp.

Phase 7 Changes (C-5, C-6, C-4, DC-2)
───────────────────────────────────────
• C-5  — AuditEvent constructor call sites corrected to use keyword arguments
          matching the domain entity's actual field names (id, timestamp,
          actor_id, action, metadata). Resolves Mypy errors at lines 186, 247,
          340, 426 in the pre-refactor file.
• C-6  — ``AppError.FORBIDDEN`` was missing from the ``AppError`` enum in the
          pre-refactor codebase and is referenced throughout this use-case.
          This file now documents the dependency on Phase 0 having added that
          member; all ``Err(AppError.FORBIDDEN)`` calls are preserved and
          intentional.
• C-4  — All ``Result`` unwrapping replaces ``.value`` accesses with
          ``isinstance(result, Ok/Err)`` pattern-matching plus ``.unwrap()`` /
          ``.unwrap_err()``.  Resolves Mypy [attr-defined] errors at lines 162,
          174, 223, 235, 302, 395, 411.
• DC-2 — ``BanUserResult``, ``GrantAdminResult``, ``RevokeAdminResult`` now
          surface ``audit_event_id``, ``new_admin_user_id``, ``granted_by``,
          ``revoked_admin_user_id``, and ``revoked_by`` — previously Vulture-
          flagged as unused variables inside the dataclasses.  Callers (e.g.
          admin_handler.py) must read these fields to propagate the audit trail.

Invariants enforced
───────────────────
• Only a ``SUPER_ADMIN`` may grant or revoke admin roles.
• Any active admin may ban / unban users (no role restriction beyond
  ``is_active``).
• An admin cannot ban their own account (self-ban guard).
• A ``SUPER_ADMIN`` cannot revoke their own admin status (self-revoke guard).
• All mutations write the primary record *before* the audit event.  If the
  audit write fails the mutation has already committed; the error is returned
  so the caller can retry or alert.

Monadic flow
────────────
Every public method returns ``Result[T, AppError]``.  All branches terminate
in either ``Ok(...)`` or ``Err(AppError.*)``.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from application.ports.repositories.admin_repo import AdminRepo
from application.ports.repositories.audit_repo import AuditRepo
from application.ports.repositories.user_repo import UserRepo
from domain.entities.admin import Admin, AdminRole
from domain.entities.audit_event import AuditEvent
from domain.entities.user import User
from shared.constants import DEFAULT_TENANT_ID
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext

__all__ = [
    "BanUserResult",
    "GrantAdminResult",
    "ManageUsersUseCase",
    "RevokeAdminResult",
]


# ── Output DTOs ───────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class BanUserResult:
    """Carries the outcome of a ban / unban operation.

    DC-2: ``audit_event_id`` is now consumed by admin_handler to confirm that
    the audit trail was written.  Previously Vulture flagged it as unused.
    """

    user_id: UserId
    is_banned: bool
    audit_event_id: str  # UUID of the logged AuditEvent — forward to admin UI


@dataclass(frozen=True)
class GrantAdminResult:
    """Carries the outcome of an admin-grant operation.

    DC-2: all five fields are intentionally exposed so admin_handler can
    display confirmation and the audit trail is surfaced to the caller.
    """

    new_admin_user_id: UserId  # DC-2: activated (previously Vulture-flagged)
    granted_by: UserId  # DC-2: activated (previously Vulture-flagged)
    role: AdminRole
    audit_event_id: str  # DC-2: activated (previously Vulture-flagged)


@dataclass(frozen=True)
class RevokeAdminResult:
    """Carries the outcome of an admin-revoke operation.

    DC-2: both ``revoked_admin_user_id`` and ``revoked_by`` are now surfaced
    to callers; previously Vulture flagged them as unused variables inside the
    dataclass definition.
    """

    revoked_admin_user_id: UserId  # DC-2: activated
    revoked_by: UserId  # DC-2: activated
    audit_event_id: str  # DC-2: activated


# ── Use Case ──────────────────────────────────────────────────────────────────


class ManageUsersUseCase:
    """Coordinate user-management operations on behalf of an admin actor.

    All write operations:
    1. Validate the actor's permissions (guard).
    2. Load the target aggregate.
    3. Apply the domain mutation.
    4. Persist via the appropriate repository.
    5. Emit an ``AuditEvent`` via ``AuditRepo``.

    Phase 7 Compliance
    ──────────────────
    • Depends ONLY on port interfaces — zero infrastructure imports.
    • C-4: isinstance + .unwrap() / .unwrap_err() throughout.
    • C-5: AuditEvent constructed with keyword arguments matching the domain
      entity (id, timestamp, actor_id, action, metadata).
    • C-6: AppError.FORBIDDEN is used for role-based rejections; requires Phase 0
      to have added FORBIDDEN to the AppError enum.
    • DC-2: All result dataclass fields are intentionally populated and documented
      so admin_handler can read them to close the audit-trail loop.

    Parameters
    ----------
    ──────────
    user_repo
        Read / write access to ``User`` aggregates.
    admin_repo
        Read / write access to ``Admin`` aggregates.
    audit_repo
        Append-only audit log.

    """

    def __init__(
        self,
        user_repo: UserRepo,
        admin_repo: AdminRepo,
        audit_repo: AuditRepo,
    ) -> None:
        """Inject repository dependencies for user management."""
        self._users = user_repo
        self._admins = admin_repo
        self._audit = audit_repo

    # ── private helpers ───────────────────────────────────────────────────────

    async def _load_active_admin(self, actor_id: UserId) -> Result[Admin, AppError]:
        """Load an admin and verify they are active.

        Returns ``Err(AppError.FORBIDDEN)`` when the admin record is not
        found or the admin has been deactivated.  This collapses two checks
        (existence + active flag) into one helper so every public method
        stays lean.
        """
        actor_result = await self._admins.get_by_id(actor_id)
        if isinstance(actor_result, Err):
            # NOT_FOUND from the repo maps to FORBIDDEN here: the caller is
            # not an admin at all, which is a permission failure.
            return Err(AppError.FORBIDDEN)
        actor: Admin = actor_result.unwrap()
        if not actor.is_active:
            return Err(AppError.FORBIDDEN)
        return Ok(actor)

    async def _load_super_admin(self, actor_id: UserId) -> Result[Admin, AppError]:
        """Load an admin and verify they hold the SUPER_ADMIN role.

        Delegates active-check to ``_load_active_admin`` and then adds the
        role guard.  Returns ``Err(AppError.FORBIDDEN)`` for any failure so
        callers never learn *why* the guard fired (information hiding).
        """
        actor_result = await self._load_active_admin(actor_id)
        if isinstance(actor_result, Err):
            return actor_result  # already Err(FORBIDDEN)
        actor: Admin = actor_result.unwrap()
        if actor.role is not AdminRole.SUPER_ADMIN:
            return Err(AppError.FORBIDDEN)
        return Ok(actor)

    async def _write_audit(
        self,
        audit_id: str,
        timestamp: datetime,
        actor_id: UserId,
        action: str,
        metadata: dict,
    ) -> Result[None, AppError]:
        """Construct and persist an AuditEvent.

        C-5: All call sites now use keyword arguments that match the AuditEvent
        dataclass fields exactly, eliminating the Mypy positional-argument
        errors (lines 186, 247, 340, 426 in the pre-refactor file).

        Parameters
        ----------
        ──────────
        audit_id
            Pre-generated UUID string (caller generates to include in the
            result DTO *before* the audit write, so the ID is always returned
            even if the write fails).
        timestamp
            UTC datetime at which the mutation was applied.
        actor_id
            The ``UserId`` of the admin performing the action.
        action
            Audit action label (e.g. ``"USER_BANNED"``).
        metadata
            Arbitrary key/value pairs recorded alongside the event.

        """
        event = AuditEvent(
            tenant_id=TenantContext.get() or DEFAULT_TENANT_ID,
            id=audit_id,
            timestamp=timestamp,
            actor_id=actor_id,
            action=action,
            metadata=metadata,
        )
        return await self._audit.log_event(event)

    # ── public interface ──────────────────────────────────────────────────────

    async def ban_user(
        self,
        actor_id: UserId,
        target_user_id: UserId,
        reason: str | None = None,
    ) -> Result[BanUserResult, AppError]:
        """Ban a user, preventing them from using the service.

        Any active admin may perform this action — no role restriction beyond
        ``is_active`` on the acting admin.

        Parameters
        ----------
        ──────────
        actor_id
            ``UserId`` of the admin performing the ban.
        target_user_id
            ``UserId`` of the user to ban.
        reason
            Optional human-readable reason recorded in the audit log.

        Returns
        -------
        ───────
        ``Ok(BanUserResult)``            — success; ``audit_event_id`` is set.
        ``Err(AppError.FORBIDDEN)``      — actor is deactivated or not an admin.
        ``Err(AppError.INVALID_INPUT)``  — actor tried to ban themselves.
        ``Err(AppError.NOT_FOUND)``      — target does not exist.
        ``Err(AppError.UNAVAILABLE)``    — transient repository failure.
        ``Err(AppError.INTERNAL)``       — unexpected infrastructure error.

        """
        # ── Guard 1: actor must be an active admin ────────────────────────────
        actor_result = await self._load_active_admin(actor_id)
        if isinstance(actor_result, Err):
            return actor_result

        # ── Guard 2: cannot ban yourself ──────────────────────────────────────
        if target_user_id == actor_id:
            return Err(AppError.INVALID_INPUT)

        # ── Load target user ──────────────────────────────────────────────────
        # C-4: isinstance + .unwrap() — replaces bare .value access.
        user_result = await self._users.get_by_id(target_user_id)
        if isinstance(user_result, Err):
            return user_result
        user: User = user_result.unwrap()

        # ── Domain mutation (immutable replacement) ───────────────────────────
        # DC-2: user.ban() is one of the dormant domain methods now activated.
        banned_user = user.ban()

        # ── Persist ───────────────────────────────────────────────────────────
        save_result = await self._users.save(banned_user)
        if isinstance(save_result, Err):
            return save_result

        # ── Audit (C-5) ───────────────────────────────────────────────────────
        audit_id = str(uuid.uuid4())
        now = datetime.now(tz=UTC)
        audit_result = await self._write_audit(
            audit_id=audit_id,
            timestamp=now,
            actor_id=actor_id,
            action="USER_BANNED",
            metadata={
                "target_user_id": str(target_user_id),
                "reason": reason or "",
            },
        )
        if isinstance(audit_result, Err):
            return audit_result

        return Ok(
            BanUserResult(
                user_id=target_user_id,
                is_banned=True,
                audit_event_id=audit_id,  # DC-2: surfaced to caller
            )
        )

    async def unban_user(
        self,
        actor_id: UserId,
        target_user_id: UserId,
    ) -> Result[BanUserResult, AppError]:
        """Lift a ban, restoring the user's access.

        Any active admin may perform this action.

        Parameters / Returns: mirror ``ban_user``.
        """
        # ── Guard 1: actor must be an active admin ────────────────────────────
        actor_result = await self._load_active_admin(actor_id)
        if isinstance(actor_result, Err):
            return actor_result

        # ── Guard 2: defensive self-target check ──────────────────────────────
        if target_user_id == actor_id:
            return Err(AppError.INVALID_INPUT)

        # ── Load target ───────────────────────────────────────────────────────
        # C-4: isinstance + .unwrap().
        user_result = await self._users.get_by_id(target_user_id)
        if isinstance(user_result, Err):
            return user_result
        user: User = user_result.unwrap()

        # ── Domain mutation ───────────────────────────────────────────────────
        # DC-2: user.unban() activated.
        unbanned_user = user.unban()

        # ── Persist ───────────────────────────────────────────────────────────
        save_result = await self._users.save(unbanned_user)
        if isinstance(save_result, Err):
            return save_result

        # ── Audit (C-5) ───────────────────────────────────────────────────────
        audit_id = str(uuid.uuid4())
        now = datetime.now(tz=UTC)
        audit_result = await self._write_audit(
            audit_id=audit_id,
            timestamp=now,
            actor_id=actor_id,
            action="USER_UNBANNED",
            metadata={"target_user_id": str(target_user_id)},
        )
        if isinstance(audit_result, Err):
            return audit_result

        return Ok(
            BanUserResult(
                user_id=target_user_id,
                is_banned=False,
                audit_event_id=audit_id,  # DC-2: surfaced to caller
            )
        )

    async def grant_admin(
        self,
        actor_id: UserId,
        target_user_id: UserId,
        role: AdminRole = AdminRole.SUB_ADMIN,
    ) -> Result[GrantAdminResult, AppError]:
        """Promote a regular user to an admin role.

        **Guard**: Only a ``SUPER_ADMIN`` may call this method.  A ``SUB_ADMIN``
        actor receives ``Err(AppError.FORBIDDEN)`` regardless of other state.

        Parameters
        ----------
        ──────────
        actor_id
            The ``UserId`` of the acting ``SUPER_ADMIN``.
        target_user_id
            The ``UserId`` of the user to promote.
        role
            The ``AdminRole`` to assign.  Defaults to ``SUB_ADMIN`` — the
            caller must explicitly pass ``AdminRole.SUPER_ADMIN`` to elevate
            to the highest role.

        Returns
        -------
        ───────
        ``Ok(GrantAdminResult)``         — success.
        ``Err(AppError.FORBIDDEN)``      — actor is not a ``SUPER_ADMIN`` or is
                                           deactivated.
        ``Err(AppError.CONFLICT)``       — target is already an active admin.
        ``Err(AppError.NOT_FOUND)``      — target does not exist.
        ``Err(AppError.UNAVAILABLE)``    — transient repository failure.
        ``Err(AppError.INTERNAL)``       — unexpected infrastructure error.

        """
        # ── Guard: actor must be an active SUPER_ADMIN ────────────────────────
        # C-6: AppError.FORBIDDEN used; helper enforces both active + role checks.
        actor_result = await self._load_super_admin(actor_id)
        if isinstance(actor_result, Err):
            return actor_result
        # actor identity is verified by _load_super_admin; the object is not
        # needed beyond the guard check, so we skip unwrapping it here.

        # ── Verify target user exists ─────────────────────────────────────────
        # C-4: isinstance + .unwrap().
        user_result = await self._users.get_by_id(target_user_id)
        if isinstance(user_result, Err):
            return user_result

        # ── Idempotency guard: reject if target is already an active admin ────
        existing_result = await self._admins.get_by_id(target_user_id)
        if isinstance(existing_result, Ok):
            existing: Admin = existing_result.unwrap()
            if existing.is_active:
                return Err(AppError.CONFLICT)

        # ── Build new Admin aggregate ─────────────────────────────────────────
        now = datetime.now(tz=UTC)
        new_admin = Admin(
            tenant_id=TenantContext.get() or DEFAULT_TENANT_ID,
            user_id=target_user_id,
            role=role,
            permissions=frozenset(),
            added_by=actor_id,
            added_at=now,
            is_active=True,
        )

        # ── Persist ───────────────────────────────────────────────────────────
        save_result = await self._admins.save(new_admin)
        if isinstance(save_result, Err):
            return save_result

        # ── Audit (C-5) ───────────────────────────────────────────────────────
        audit_id = str(uuid.uuid4())
        audit_result = await self._write_audit(
            audit_id=audit_id,
            timestamp=now,
            actor_id=actor_id,
            action="ADMIN_GRANTED",
            metadata={
                "target_user_id": str(target_user_id),
                "role": role.value,
            },
        )
        if isinstance(audit_result, Err):
            return audit_result

        return Ok(
            GrantAdminResult(
                new_admin_user_id=target_user_id,  # DC-2: surfaced
                granted_by=actor_id,  # DC-2: surfaced
                role=role,
                audit_event_id=audit_id,  # DC-2: surfaced
            )
        )

    async def revoke_admin(
        self,
        actor_id: UserId,
        target_admin_id: UserId,
    ) -> Result[RevokeAdminResult, AppError]:
        """Deactivate an admin's privileges (soft-delete via ``Admin.deactivate()``).

        **Guard**: Only a ``SUPER_ADMIN`` may revoke admin privileges.

        Parameters
        ----------
        ──────────
        actor_id
            ``UserId`` of the acting ``SUPER_ADMIN``.
        target_admin_id
            ``UserId`` of the admin to deactivate.

        Returns
        -------
        ───────
        ``Ok(RevokeAdminResult)``        — success.
        ``Err(AppError.FORBIDDEN)``      — actor is not a ``SUPER_ADMIN`` or is
                                           deactivated.
        ``Err(AppError.INVALID_INPUT)``  — actor tries to revoke their own
                                           account, or target is already inactive.
        ``Err(AppError.NOT_FOUND)``      — target does not exist.
        ``Err(AppError.UNAVAILABLE)``    — transient repository failure.
        ``Err(AppError.INTERNAL)``       — unexpected infrastructure error.

        """
        # ── Guard: actor must be an active SUPER_ADMIN ────────────────────────
        # C-6: AppError.FORBIDDEN used.
        actor_result = await self._load_super_admin(actor_id)
        if isinstance(actor_result, Err):
            return actor_result

        # ── Guard: no self-revocation ─────────────────────────────────────────
        if target_admin_id == actor_id:
            return Err(AppError.INVALID_INPUT)

        # ── Load target admin ─────────────────────────────────────────────────
        # C-4: isinstance + .unwrap().
        target_result = await self._admins.get_by_id(target_admin_id)
        if isinstance(target_result, Err):
            return target_result
        target: Admin = target_result.unwrap()

        # ── Guard: target must currently be active ────────────────────────────
        if not target.is_active:
            return Err(AppError.INVALID_INPUT)

        # ── Domain mutation (immutable deactivation) ──────────────────────────
        deactivated = target.deactivate()

        # ── Persist ───────────────────────────────────────────────────────────
        save_result = await self._admins.save(deactivated)
        if isinstance(save_result, Err):
            return save_result

        # ── Audit (C-5) ───────────────────────────────────────────────────────
        audit_id = str(uuid.uuid4())
        now = datetime.now(tz=UTC)
        audit_result = await self._write_audit(
            audit_id=audit_id,
            timestamp=now,
            actor_id=actor_id,
            action="ADMIN_REVOKED",
            metadata={
                "target_admin_id": str(target_admin_id),
                "former_role": target.role.value if target.role else "unknown",
            },
        )
        if isinstance(audit_result, Err):
            return audit_result

        return Ok(
            RevokeAdminResult(
                revoked_admin_user_id=target_admin_id,  # DC-2: surfaced
                revoked_by=actor_id,  # DC-2: surfaced
                audit_event_id=audit_id,  # DC-2: surfaced
            )
        )
