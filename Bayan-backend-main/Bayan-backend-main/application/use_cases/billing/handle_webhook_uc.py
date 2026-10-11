"""Use Case: Handle Billing Webhook — verifies + idempotently fulfils.

P1-2 contract: *a charge webhook fulfils the subscription exactly once under
replay*.  Implementation order guarantees this even at the edges:

1. Verify the PSP signature (``billing.verify_webhook``) — reject forged/expired.
2. Fast-path: if the ledger already recorded ``(provider, event_id)`` → no-op Ok.
3. Fulfil (or refund) the tenant — setting a tier is naturally idempotent, so
   a crash between steps 3 and 4 is safe on Stripe's automatic webhook retry.
4. Record the event in the ``billing_events`` ledger.  If a concurrent
   worker won the race (IntegrityError → ``Ok(False)``), treat as already done.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from uuid import uuid4

from application.ports.external.billing_port import BillingPort, WebhookEvent
from application.ports.repositories.billing_event_repo import BillingEventRepo
from domain.entities.billing_event import BillingEvent
from domain.value_objects.tenant_tier import TenantTier
from shared.errors import AppError
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)

_SUCCESS_EVENTS = {"checkout.session.completed", "invoice.paid"}
_REFUND_EVENTS = {"charge.refunded", "customer.subscription.deleted"}
_FAILURE_EVENTS = {"invoice.payment_failed", "charge.failed"}


@dataclass(frozen=True, slots=True, kw_only=True)
class HandleWebhookInput:
    payload: bytes
    signature: str


@dataclass(frozen=True, slots=True, kw_only=True)
class HandleWebhookOutput:
    event_id: str
    provider: str
    event_type: str
    replayed: bool
    tenant_id: object | None = None
    tier: TenantTier | None = None


class HandleWebhookUseCase:
    def __init__(
        self,
        billing_port: BillingPort,
        event_repo: BillingEventRepo,
    ) -> None:
        self._billing = billing_port
        self._event_repo = event_repo

    async def __call__(self, input_dto: HandleWebhookInput) -> Result[HandleWebhookOutput, AppError]:
        match await self._billing.verify_webhook(input_dto.payload, input_dto.signature):
            case Ok(event):
                return await self._process(event)
            case Err(e):
                return Err(e)
        return Err(AppError.INTERNAL)

    async def _process(self, event: WebhookEvent) -> Result[HandleWebhookOutput, AppError]:
        if not event.provider_event_id:
            return Err(AppError.INVALID_INPUT)

        # ── Fast-path: already processed (replayed webhook) ──────────────
        match await self._event_repo.exists(event.provider, event.provider_event_id):
            case Err(e):
                return Err(e)
            case Ok(True):
                logger.info("[HandleWebhook] replay ignored for event=%s", event.provider_event_id)
                return Ok(
                    HandleWebhookOutput(
                        event_id=event.provider_event_id,
                        provider=event.provider,
                        event_type=event.event_type,
                        replayed=True,
                    )
                )

        # ── Fulfil / refund first, then record (see module docstring) ────
        if event.event_type in _SUCCESS_EVENTS:
            result: Result[TenantTier, AppError] = await self._billing.fulfill_subscription(
                tenant_id=event.tenant_id, tier=event.tier, provider_event_id=event.provider_event_id
            )
        elif event.event_type in _REFUND_EVENTS:
            result = await self._billing.refund_subscription(
                tenant_id=event.tenant_id, provider_event_id=event.provider_event_id
            )
        elif event.event_type in _FAILURE_EVENTS:
            result = Ok(TenantTier.FREE)  # recorded only; no tier change
            logger.warning(
                "[HandleWebhook] payment failure event=%s tenant=%s", event.provider_event_id, event.tenant_id
            )
        else:
            return Err(AppError.INVALID_INPUT)

        match result:
            case Ok(tier):
                ledger_event = BillingEvent(
                    id=uuid4().hex,
                    tenant_id=event.tenant_id,
                    provider=event.provider,
                    provider_event_id=event.provider_event_id,
                    event_type=event.event_type,
                    tier=tier.value,
                    amount_cents=event.amount_cents,
                    currency=event.currency,
                    raw=event.raw,
                )
                match await self._event_repo.record(ledger_event):
                    case Err(e):
                        return Err(e)
                    case Ok(_):
                        return Ok(
                            HandleWebhookOutput(
                                event_id=event.provider_event_id,
                                provider=event.provider,
                                event_type=event.event_type,
                                replayed=False,
                                tenant_id=event.tenant_id,
                                tier=tier,
                            )
                        )
            case Err(e):
                logger.error("[HandleWebhook] fulfilment failed event=%s: %s", event.provider_event_id, e)
                return Err(e)
        return Err(AppError.INTERNAL)
