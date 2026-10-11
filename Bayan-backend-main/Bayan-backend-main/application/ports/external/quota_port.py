"""Outbound Port — Quota enforcement for tier-based resource limits.

SaaS Transformation — Phase 1, S4 (Tier Enforcement & Quota Checks)
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from domain.value_objects.tenant_tier import TenantTier
from shared.errors import AppError
from shared.ids import TenantId
from shared.result import Result

__all__ = ["QuotaMetric", "QuotaPort"]


class QuotaMetric:
    """Canonical metric names used by the ``@enforce_quota`` decorator."""

    BOOKS_STORED = "books_stored"
    API_CALLS = "api_calls"


@runtime_checkable
class QuotaPort(Protocol):
    """Outbound port for tier-based quota enforcement.

    Implementations track per-tenant resource usage via a fast counter
    (typically Redis) and compare against the limits defined on the
    tenant's ``TenantTier``.
    """

    async def check_quota(
        self,
        tenant_id: TenantId,
        tier: TenantTier,
        metric: str,
        limit_attr: str,
    ) -> Result[bool, AppError]:
        """Check whether *tenant_id* has remaining capacity for *metric*.

        Returns ``Ok(True)`` if current usage is below the tier limit,
        ``Ok(False)`` if the quota is exhausted, or ``Err(AppError)``
        on infrastructure failure.
        """
        ...

    async def get_usage(
        self,
        tenant_id: TenantId,
        metric: str,
    ) -> int:
        """Return the current usage count for *metric* under *tenant_id*."""
        ...

    async def increment(
        self,
        tenant_id: TenantId,
        metric: str,
        delta: int = 1,
    ) -> Result[None, AppError]:
        """Increment the usage counter for *metric* by *delta*.

        Called **after** a successful use-case execution so the counter
        reflects real usage (not speculative holds).
        """
        ...
