"""Use Case: Select Tier — upgrade/downgrade a tenant's subscription.

SaaS Transformation — Phase 1, S3 (Mock Billing Port & Adapter)
"""

from __future__ import annotations

from dataclasses import dataclass

from application.ports.external.billing_port import BillingPort
from domain.value_objects.tenant_tier import TenantTier
from shared.errors import AppError
from shared.ids import TenantId
from shared.result import Result


@dataclass(frozen=True, slots=True, kw_only=True)
class SelectTierInput:
    tenant_id: TenantId
    tier: TenantTier


class SelectTierUseCase:
    """Allow a tenant admin to select / upgrade their subscription tier."""

    def __init__(self, billing_port: BillingPort) -> None:
        self._billing = billing_port

    async def __call__(self, input_dto: SelectTierInput) -> Result[TenantTier, AppError]:
        return await self._billing.select_tier(
            tenant_id=input_dto.tenant_id,
            tier=input_dto.tier,
        )
