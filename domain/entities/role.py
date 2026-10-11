"""Role — an RBAC role that bundles a set of Permissions.

BAYAN AUTH MIGRATION
────────────────────
"""

from __future__ import annotations

from dataclasses import dataclass, field

from domain.value_objects.permissions import Permission
from shared.ids import RoleId, TenantId
from shared.time_utils import UtcDatetime, utc_now


@dataclass(frozen=True, slots=True, kw_only=True)
class Role:
    """An RBAC role with an associated set of Permissions."""

    tenant_id: TenantId
    id: RoleId
    name: str
    slug: str
    description: str = ""
    permissions: frozenset[Permission] = field(default_factory=frozenset)
    is_system_role: bool = False
    created_at: UtcDatetime = field(default_factory=utc_now)
    updated_at: UtcDatetime = field(default_factory=utc_now)

    # ── Domain queries ────────────────────────────────────────

    def has_permission(self, permission: Permission) -> bool:
        return permission in self.permissions

    # ── Domain behaviour ──────────────────────────────────────

    def grant(self, permission: Permission) -> Role:
        return Role(
            tenant_id=self.tenant_id,
            id=self.id,
            name=self.name,
            slug=self.slug,
            description=self.description,
            permissions=self.permissions | frozenset({permission}),
            is_system_role=self.is_system_role,
            created_at=self.created_at,
            updated_at=utc_now(),
        )

    def revoke(self, permission: Permission) -> Role:
        return Role(
            tenant_id=self.tenant_id,
            id=self.id,
            name=self.name,
            slug=self.slug,
            description=self.description,
            permissions=self.permissions - frozenset({permission}),
            is_system_role=self.is_system_role,
            created_at=self.created_at,
            updated_at=utc_now(),
        )
