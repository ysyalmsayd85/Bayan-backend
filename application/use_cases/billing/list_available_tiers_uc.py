"""Use Case: List Available Tiers — return all subscription tiers.

SaaS Transformation — Phase 1, S3 (Mock Billing Port & Adapter)
"""

from __future__ import annotations

from application.ports.external.billing_port import BillingPort, TierInfo
from shared.errors import AppError
from shared.result import Result


class ListAvailableTiersUseCase:
    """Return all subscription tiers with their resource limits."""

    def __init__(self, billing_port: BillingPort) -> None:
        self._billing = billing_port

    async def __call__(self) -> Result[list[TierInfo], AppError]:
        return await self._billing.list_available_tiers()
