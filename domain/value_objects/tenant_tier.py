"""tenant_tier.py — Tenant tier and status value objects.

SAAS TRANSFORMATION — Phase 1, S1
"""

from __future__ import annotations

from enum import StrEnum

__all__ = ["TenantStatus", "TenantTier"]


class TenantTier(StrEnum):
    """Subscription tier for a tenant organisation.

    Each tier grants different resource limits and feature access.
    """

    FREE = "FREE"
    BASIC = "BASIC"
    PRO = "PRO"
    ENTERPRISE = "ENTERPRISE"

    @property
    def max_books(self) -> int:
        return {
            TenantTier.FREE: 100,
            TenantTier.BASIC: 1000,
            TenantTier.PRO: 10000,
            TenantTier.ENTERPRISE: 999999,
        }[self]

    @property
    def max_users(self) -> int:
        return {
            TenantTier.FREE: 1,
            TenantTier.BASIC: 5,
            TenantTier.PRO: 25,
            TenantTier.ENTERPRISE: 999,
        }[self]

    @property
    def api_rate_per_minute(self) -> int:
        return {
            TenantTier.FREE: 30,
            TenantTier.BASIC: 100,
            TenantTier.PRO: 500,
            TenantTier.ENTERPRISE: 5000,
        }[self]

    @property
    def harvester_priority(self) -> int:
        return {
            TenantTier.FREE: 0,
            TenantTier.BASIC: 1,
            TenantTier.PRO: 2,
            TenantTier.ENTERPRISE: 3,
        }[self]


class TenantStatus(StrEnum):
    """Lifecycle status of a tenant account."""

    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    TRIAL_EXPIRED = "TRIAL_EXPIRED"
