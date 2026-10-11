"""Pure domain entity for a multi-tenant organisation.

SAAS TRANSFORMATION — Phase 1, S1
"""

from __future__ import annotations

from dataclasses import dataclass, field

from domain.value_objects.tenant_tier import TenantStatus, TenantTier
from shared.ids import TenantId
from shared.time_utils import UtcDatetime, utc_now


@dataclass(frozen=True, slots=True, kw_only=True)
class Tenant:
    """A tenant organisation in the multi-tenant system.

    Fields
    ------
    id:
        Unique identifier for this tenant.
    name:
        Human-readable organisation name.
    slug:
        Unique URL-safe identifier used for schema namespacing
        (``tenant_{slug}``).
    tier:
        Current subscription tier determining resource limits.
    status:
        Current lifecycle status of the tenant account.
    settings:
        Arbitrary JSON-serialisable configuration (white-label
        settings, feature flags, etc.).
    created_at:
        When this tenant was created.
    updated_at:
        When this tenant was last modified.
    """

    id: TenantId
    name: str
    slug: str
    tier: TenantTier = TenantTier.FREE
    status: TenantStatus = TenantStatus.ACTIVE
    settings: dict = field(default_factory=dict)
    created_at: UtcDatetime = field(default_factory=utc_now)
    updated_at: UtcDatetime = field(default_factory=utc_now)

    @property
    def is_active(self) -> bool:
        return self.status == TenantStatus.ACTIVE
