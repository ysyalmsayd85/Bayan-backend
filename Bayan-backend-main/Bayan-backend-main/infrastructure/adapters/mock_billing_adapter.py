"""Mock billing adapter — simulated subscription management on a config flag.

P1-2: Retained behind ``BILLING_MOCK_BILLING_ENABLED=true`` for local dev.
Implements the full :class:`BillingPort` surface (checkout / webhook /
fulfilment are stubbed with deterministic values) so the same use cases and
routers run in both mock and real modes.
"""

from __future__ import annotations

import dataclasses
import logging

from application.ports.external.billing_port import (
    BillingPort,
    CheckoutSession,
    TierInfo,
    WebhookEvent,
)
from application.ports.repositories.tenant_repo import TenantRepo
from domain.value_objects.tenant_tier import TenantTier
from shared.errors import AppError
from shared.ids import TenantId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


class MockBillingAdapter(BillingPort):
    """Simulated billing that stores tier info in ``TenantRepo``."""

    def __init__(self, tenant_repo: TenantRepo) -> None:
        self._tenant_repo = tenant_repo
        self._mock_signature_secret = "mock-webhook-secret"  # noqa: S105

    async def select_tier(
        self,
        tenant_id: TenantId,
        tier: TenantTier,
    ) -> Result[TenantTier, AppError]:
        match await self._tenant_repo.get_by_id(tenant_id):
            case Ok(tenant):
                updated = dataclasses.replace(tenant, tier=tier)
                match await self._tenant_repo.save(updated):
                    case Ok(_):
                        return Ok(tier)
                    case Err(e):
                        return Err(e)
            case Err(e):
                return Err(e)
        return Err(AppError.UNAVAILABLE)

    async def get_current_tier(
        self,
        tenant_id: TenantId,
    ) -> Result[TenantTier, AppError]:
        match await self._tenant_repo.get_by_id(tenant_id):
            case Ok(tenant):
                return Ok(tenant.tier)
            case Err(e):
                if e is AppError.NOT_FOUND:
                    from domain.entities.tenant import Tenant

                    default = Tenant(
                        id=tenant_id,
                        name="Auto-created",
                        slug="auto-created",
                        tier=TenantTier.FREE,
                    )
                    save_res = await self._tenant_repo.save(default)
                    if isinstance(save_res, Ok):
                        return Ok(TenantTier.FREE)
                return Err(e)
        return Err(AppError.UNAVAILABLE)

    async def list_available_tiers(
        self,
    ) -> Result[list[TierInfo], AppError]:
        tiers = [
            TierInfo(
                tier=t,
                max_books=t.max_books,
                max_users=t.max_users,
                api_rate_per_minute=t.api_rate_per_minute,
                harvester_priority=t.harvester_priority,
            )
            for t in TenantTier
        ]
        return Ok(tiers)

    # ── Payment lifecycle (stubbed for dev) ──────────────────────────────
    async def create_checkout(self, tenant_id: TenantId, tier: TenantTier) -> Result[CheckoutSession, AppError]:
        return Ok(
            CheckoutSession(
                provider="mock",
                session_id=f"mock_cs_{str(tenant_id)[:12]}",
                url=f"https://billing.local/checkout/{tenant_id!s}?tier={tier.value}",
            )
        )

    async def verify_webhook(self, payload: bytes, signature: str) -> Result[WebhookEvent, AppError]:
        if not signature:
            return Err(AppError.INVALID_INPUT)
        try:
            import json

            data = json.loads(payload.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return Err(AppError.INVALID_INPUT)
        event_id = data.get("provider_event_id") or data.get("id") or ""
        event_type = data.get("event_type", "checkout.session.completed")
        tier = TenantTier(data.get("tier", "FREE"))
        tenant_raw = data.get("tenant_id") or data.get("client_reference_id") or ""
        return Ok(
            WebhookEvent(
                event_type=event_type,
                provider="mock",
                provider_event_id=event_id,
                tenant_id=TenantId(tenant_raw),
                tier=tier,
                raw=data,
            )
        )

    async def fulfill_subscription(
        self, tenant_id: TenantId, tier: TenantTier, provider_event_id: str
    ) -> Result[TenantTier, AppError]:
        return await self.select_tier(tenant_id, tier)

    async def refund_subscription(self, tenant_id: TenantId, provider_event_id: str) -> Result[TenantTier, AppError]:
        return await self.select_tier(tenant_id, TenantTier.FREE)
