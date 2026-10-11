"""Use Case: Create Checkout — open a PSP (Stripe) checkout session.

P1-2: Real billing replaces the mock. A tenant admin requests a checkout URL
for a given tier; the PSP session carries the tenant id + tier in metadata so
the webhook can fulfil idempotently later.
"""

from __future__ import annotations

from dataclasses import dataclass

from application.ports.external.billing_port import BillingPort, CheckoutSession
from domain.value_objects.tenant_tier import TenantTier
from shared.errors import AppError
from shared.ids import TenantId
from shared.result import Result


@dataclass(frozen=True, slots=True, kw_only=True)
class CreateCheckoutInput:
    tenant_id: TenantId
    tier: TenantTier


class CreateCheckoutUseCase:
    def __init__(self, billing_port: BillingPort) -> None:
        self._billing = billing_port

    async def __call__(self, input_dto: CreateCheckoutInput) -> Result[CheckoutSession, AppError]:
        return await self._billing.create_checkout(
            tenant_id=input_dto.tenant_id,
            tier=input_dto.tier,
        )
