"""Pure domain entity for admin accounts."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from domain.value_objects.permissions import Permission
from shared.ids import RoleId, TenantId, UserId
from shared.time_utils import UtcDatetime, utc_now


class AdminRole(StrEnum):
    SUPER_ADMIN = "super_admin"
    SUB_ADMIN = "sub_admin"


@dataclass(frozen=True, slots=True, kw_only=True)
class Admin:
    """An admin is a User who has been elevated with a Role and a Permission set."""

    # ── Tenant ────────────────────────────────────────────────
    tenant_id: TenantId

    # ── Identity ──────────────────────────────────────────────
    user_id: UserId

    # ── Telegram identity (legacy) ────────────────────────────
    username: str | None = None
    full_name: str | None = None

    # ── Backward-compat legacy role ───────────────────────────
    role: AdminRole | None = None

    # ── Access control ────────────────────────────────────────
    role_id: RoleId | None = None
    super_admin: bool = False
    permissions: frozenset[Permission] = field(default_factory=frozenset)

    # ── Provenance ────────────────────────────────────────────
    added_by: UserId | None = None
    added_at: UtcDatetime = field(default_factory=utc_now)
    is_active: bool = True

    def __post_init__(self) -> None:
        if self.role is not None:
            if self.role == AdminRole.SUPER_ADMIN:
                object.__setattr__(self, "super_admin", True)
            if self.role_id is None:
                object.__setattr__(self, "role_id", RoleId(1))

    # ── Domain queries ────────────────────────────────────────

    @property
    def is_super_admin(self) -> bool:
        return self.super_admin

    def has_permission(self, permission: Permission) -> bool:
        if self.super_admin:
            return True
        return permission in self.permissions

    def grant(self, permission: Permission) -> Admin:
        return Admin(
            tenant_id=self.tenant_id,
            user_id=self.user_id,
            username=self.username,
            full_name=self.full_name,
            role_id=self.role_id,
            super_admin=self.super_admin,
            permissions=self.permissions | frozenset({permission}),
            added_by=self.added_by,
            added_at=self.added_at,
            is_active=self.is_active,
        )

    def revoke(self, permission: Permission) -> Admin:
        return Admin(
            tenant_id=self.tenant_id,
            user_id=self.user_id,
            username=self.username,
            full_name=self.full_name,
            role_id=self.role_id,
            super_admin=self.super_admin,
            permissions=self.permissions - frozenset({permission}),
            added_by=self.added_by,
            added_at=self.added_at,
            is_active=self.is_active,
        )

    def deactivate(self) -> Admin:
        return Admin(
            tenant_id=self.tenant_id,
            user_id=self.user_id,
            username=self.username,
            full_name=self.full_name,
            role_id=self.role_id,
            super_admin=self.super_admin,
            permissions=self.permissions,
            added_by=self.added_by,
            added_at=self.added_at,
            is_active=False,
        )
