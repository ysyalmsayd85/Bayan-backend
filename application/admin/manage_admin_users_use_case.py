"""Use case: list, grant, and revoke admin (RBAC super_admin role).

application/admin/manage_admin_users_use_case.py

PHASE 1 — List admin users (via user_roles RBAC join table).
PHASE 2 — Grant admin role by user_id.
PHASE 3 — Revoke admin role by user_id.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from application.ports.repositories.audit_repo import AuditRepo
from application.ports.repositories.role_repo import RoleRepo
from application.ports.repositories.user_repo import UserRepo
from domain.entities.audit_event import AuditEvent
from shared.constants import DEFAULT_TENANT_ID
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext

_SUPER_ADMIN_SLUG = "super_admin"


# ── Output DTOs ────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True, kw_only=True)
class AdminUserItem:
    """A single admin user in the list response."""

    user_id: UserId
    email: str | None
    name: str | None
    granted_at: str | None
    granted_by: UserId | None
    granted_by_name: str | None


@dataclass(frozen=True, slots=True, kw_only=True)
class GrantAdminOutput:
    """Result of granting admin role."""

    user_id: UserId
    audit_event_id: str


@dataclass(frozen=True, slots=True, kw_only=True)
class RevokeAdminOutput:
    """Result of revoking admin role."""

    user_id: UserId
    was_revoked: bool
    audit_event_id: str


# ── Use Case ───────────────────────────────────────────────────────────────────


class AdminUserManagementUseCase:
    """Manage RBAC admin (super_admin) role assignments.

    Depends only on port interfaces — zero infrastructure imports.
    """

    def __init__(
        self,
        user_repo: UserRepo,
        role_repo: RoleRepo,
        audit_repo: AuditRepo,
    ) -> None:
        self._user_repo = user_repo
        self._role_repo = role_repo
        self._audit_repo = audit_repo

    # ── private helpers ────────────────────────────────────────────────────────

    async def _resolve_grant_info(
        self,
        user_id: UserId,
    ) -> tuple[str | None, UserId | None, str | None]:
        """Look up the ``ADMIN_GRANTED`` audit event for a user.

        Returns (granted_at, granted_by, granted_by_name).
        All nullable when no event is found.

        F-6.6: A single targeted query replaces the old unscoped 1000-row
        audit scan.
        """
        events_result = await self._audit_repo.get_recent_admin_grant_event(str(user_id))
        if events_result.is_err():
            return None, None, None
        event = events_result.unwrap()
        if event is None:
            return None, None, None
        granted_by = event.actor_id
        granted_by_name: str | None = None
        if granted_by is not None:
            granter_result = await self._user_repo.get_by_id(granted_by)
            if granter_result.is_ok():
                granter = granter_result.unwrap()
                granted_by_name = (
                    granter.display_name or (granter.profile.full_name if granter.profile else None) or None
                )
        ts = event.timestamp
        granted_at = ts.isoformat() if ts is not None else None
        return granted_at, granted_by, granted_by_name

    # ── public interface ───────────────────────────────────────────────────────

    async def list_admin_users(self) -> Result[list[AdminUserItem], AppError]:
        """List all users who have the super_admin role.

        Derives the list from the ``user_roles`` RBAC join table.
        """
        role_result = await self._role_repo.get_by_slug(_SUPER_ADMIN_SLUG)
        if role_result.is_err():
            return Err(role_result.error)

        user_ids_result = await self._role_repo.get_users_by_role_slug(
            _SUPER_ADMIN_SLUG,
        )
        if user_ids_result.is_err():
            return Err(user_ids_result.error)

        user_ids = user_ids_result.unwrap()
        items: list[AdminUserItem] = []
        for uid in user_ids:
            user_result = await self._user_repo.get_by_id(uid)
            if user_result.is_err():
                continue
            user = user_result.unwrap()
            name = user.display_name or (user.profile.full_name if user.profile else None) or None
            granted_at, granted_by, granted_by_name = await self._resolve_grant_info(uid)
            items.append(
                AdminUserItem(
                    user_id=uid,
                    email=user.email,
                    name=name,
                    granted_at=granted_at,
                    granted_by=granted_by,
                    granted_by_name=granted_by_name,
                )
            )

        return Ok(items)

    async def grant_admin(
        self,
        actor_id: UserId,
        target_user_id: UserId,
    ) -> Result[GrantAdminOutput, AppError]:
        """Grant the super_admin role to a user.

        Steps
        -----
        0. Verify the actor has the super_admin role.
        1. Verify the target user exists.
        2. Look up the super_admin role.
        3. Assign the role (idempotent).
        4. Write an audit event.
        """
        actor_roles = await self._role_repo.get_user_role_slugs(actor_id)
        if actor_roles.is_err():
            return Err(actor_roles.error)
        if _SUPER_ADMIN_SLUG not in actor_roles.unwrap():
            return Err(AppError.FORBIDDEN)

        user_result = await self._user_repo.get_by_id(target_user_id)
        if user_result.is_err():
            return Err(user_result.error)

        role_result = await self._role_repo.get_by_slug(_SUPER_ADMIN_SLUG)
        if role_result.is_err():
            return Err(role_result.error)
        role = role_result.unwrap()

        assign_result = await self._role_repo.assign_role_to_user(
            target_user_id,
            role.id,
        )
        if assign_result.is_err():
            return Err(assign_result.error)

        audit_id = str(uuid.uuid4())
        now = datetime.now(tz=UTC)
        tenant_id = TenantContext.get() or DEFAULT_TENANT_ID
        event = AuditEvent(
            tenant_id=tenant_id,
            id=audit_id,
            timestamp=now,
            actor_id=actor_id,
            action="ADMIN_GRANTED",
            metadata={
                "target_user_id": str(target_user_id),
                "role_slug": _SUPER_ADMIN_SLUG,
                "granted_by": str(actor_id),
            },
        )
        audit_result = await self._audit_repo.log_event(event)
        if audit_result.is_err():
            return Err(audit_result.error)

        return Ok(
            GrantAdminOutput(
                user_id=target_user_id,
                audit_event_id=audit_id,
            )
        )

    async def revoke_admin(
        self,
        actor_id: UserId,
        target_user_id: UserId,
    ) -> Result[RevokeAdminOutput, AppError]:
        """Revoke the super_admin role from a user.

        Steps
        -----
        0. Verify the actor has the super_admin role.
        1. Look up the super_admin role.
        2. Revoke the role (idempotent — no-op if not assigned).
        3. Write an audit event.
        """
        actor_roles = await self._role_repo.get_user_role_slugs(actor_id)
        if actor_roles.is_err():
            return Err(actor_roles.error)
        if _SUPER_ADMIN_SLUG not in actor_roles.unwrap():
            return Err(AppError.FORBIDDEN)

        role_result = await self._role_repo.get_by_slug(_SUPER_ADMIN_SLUG)
        if role_result.is_err():
            return Err(role_result.error)
        role = role_result.unwrap()

        revoke_result = await self._role_repo.revoke_role_from_user(
            target_user_id,
            role.id,
        )
        if revoke_result.is_err():
            return Err(revoke_result.error)

        audit_id = str(uuid.uuid4())
        now = datetime.now(tz=UTC)
        tenant_id = TenantContext.get() or DEFAULT_TENANT_ID
        event = AuditEvent(
            tenant_id=tenant_id,
            id=audit_id,
            timestamp=now,
            actor_id=actor_id,
            action="ADMIN_REVOKED",
            metadata={
                "target_user_id": str(target_user_id),
                "role_slug": _SUPER_ADMIN_SLUG,
                "revoked_by": str(actor_id),
            },
        )
        audit_result = await self._audit_repo.log_event(event)
        if audit_result.is_err():
            return Err(audit_result.error)

        return Ok(
            RevokeAdminOutput(
                user_id=target_user_id,
                was_revoked=True,
                audit_event_id=audit_id,
            )
        )
