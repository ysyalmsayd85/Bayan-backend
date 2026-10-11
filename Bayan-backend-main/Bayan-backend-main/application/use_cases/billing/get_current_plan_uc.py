"""Use Case: Get Current Plan — retrieve the active tier for a tenant.

SaaS Transformation — Phase 1, S3 (Mock Billing Port & Adapter)
"""

from __future__ import annotations

from dataclasses import dataclass

from application.ports.external.billing_port import BillingPort, TierInfo
from domain.value_objects.tenant_tier import TenantTier
from shared.errors import AppError
from shared.ids import TenantId
from shared.result import Err, Ok, Result


@dataclass(frozen=True, slots=True, kw_only=True)
class CurrentPlanOutput:
    tenant_id: TenantId
    tier: TenantTier
    limits: TierInfo


class GetCurrentPlanUseCase:
    """Return the current subscription plan and limits for a tenant."""

    def __init__(self, billing_port: BillingPort) -> None:
        self._billing = billing_port

    async def __call__(self, tenant_id: TenantId) -> Result[CurrentPlanOutput, AppError]:
        match await self._billing.get_current_tier(tenant_id):
            case Ok(tier):
                all_tiers = await self._billing.list_available_tiers()
                match all_tiers:
                    case Ok(tiers):
                        limits = next((t for t in tiers if t.tier == tier), None)
                        if limits is None:
                            return Err(AppError.NOT_FOUND)
                        return Ok(CurrentPlanOutput(tenant_id=tenant_id, tier=tier, limits=limits))
                    case _:
                        return Err(AppError.INTERNAL)
            case Err() as err:
                return err
        return Err(AppError.INTERNAL)
