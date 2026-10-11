"""Unit tests for HandleWebhookUseCase — P1-2 idempotent fulfilment.

Acceptance: *a charge webhook fulfils the subscription only once under
replay* — even when the exact same payload is delivered repeatedly, the
ledger (billing_events, unique on (provider, provider_event_id)) prevents
a second fulfilment.
"""

from __future__ import annotations

import json

import pytest

from application.ports.external.billing_port import WebhookEvent
from application.use_cases.billing.handle_webhook_uc import (
    HandleWebhookInput,
    HandleWebhookUseCase,
)
from domain.entities.billing_event import BillingEvent
from domain.value_objects.tenant_tier import TenantTier
from shared.errors import AppError
from shared.ids import TenantId
from shared.result import Err, Ok

TENANT = TenantId("tenant-123")
PRO = TenantTier.PRO


class InMemoryEventRepo:
    """Minimal in-memory ledger mirroring the unique-constraint semantics."""

    def __init__(self) -> None:
        self._events: dict[tuple[str, str], BillingEvent] = {}

    async def record(self, event: BillingEvent) -> Ok[bool]:
        key = (event.provider, event.provider_event_id)
        if key in self._events:
            return Ok(False)
        self._events[key] = event
        return Ok(True)

    async def exists(self, provider: str, provider_event_id: str) -> Ok[bool]:
        return Ok((provider, provider_event_id) in self._events)


class FakeBillingPort:
    """Configurable port recording fulfil/refund calls."""

    def __init__(self) -> None:
        self.fulfilled: list[tuple[TenantId, TenantTier, str]] = []
        self.refunded: list[tuple[TenantId, str]] = []
        self._reject = False

    def set_reject(self, reject: bool) -> None:
        self._reject = reject

    async def verify_webhook(self, payload: bytes, signature: str):
        if self._reject or signature != "valid":
            return Err(AppError.INVALID_INPUT)
        data = json.loads(payload.decode("utf-8"))
        return Ok(
            WebhookEvent(
                event_type=data["event_type"],
                provider="stripe",
                provider_event_id=data.get("id", ""),
                tenant_id=TENANT,
                tier=TenantTier(data.get("tier", "FREE")),
                amount_cents=data.get("amount_cents", 0),
                raw=data,
            )
        )

    async def fulfill_subscription(self, tenant_id, tier, provider_event_id):
        self.fulfilled.append((tenant_id, tier, provider_event_id))
        return Ok(tier)

    async def refund_subscription(self, tenant_id, provider_event_id):
        self.refunded.append((tenant_id, provider_event_id))
        return Ok(TenantTier.FREE)


@pytest.fixture
def fake_billing() -> FakeBillingPort:
    return FakeBillingPort()


@pytest.fixture
def event_repo() -> InMemoryEventRepo:
    return InMemoryEventRepo()


@pytest.fixture
def uc(fake_billing: FakeBillingPort, event_repo: InMemoryEventRepo) -> HandleWebhookUseCase:
    return HandleWebhookUseCase(billing_port=fake_billing, event_repo=event_repo)


def _payload(event_id: str = "evt_1", event_type: str = "checkout.session.completed", tier: str = "PRO") -> bytes:
    return json.dumps({"id": event_id, "event_type": event_type, "tier": tier, "amount_cents": 1999}).encode()


class TestSuccessFulfilment:
    @pytest.mark.asyncio
    async def test_checkout_completed_fulfils_once(self, uc, fake_billing) -> None:
        result = await uc(HandleWebhookInput(payload=_payload(), signature="valid"))

        assert isinstance(result, Ok)
        assert result.value.replayed is False
        assert result.value.tier == PRO
        assert fake_billing.fulfilled == [(TENANT, PRO, "evt_1")]
        assert fake_billing.refunded == []

    @pytest.mark.asyncio
    async def test_replay_ignored_no_double_fulfilment(self, uc, fake_billing) -> None:
        first = await uc(HandleWebhookInput(payload=_payload(), signature="valid"))
        assert first.is_ok() and not first.value.replayed

        second = await uc(HandleWebhookInput(payload=_payload(), signature="valid"))

        assert isinstance(second, Ok)
        assert second.value.replayed is True
        # Fulfilment must have happened exactly once across both deliveries.
        assert len(fake_billing.fulfilled) == 1

    @pytest.mark.asyncio
    async def test_same_event_id_different_payload_ignored(self, uc, fake_billing) -> None:
        await uc(HandleWebhookInput(payload=_payload(event_id="evt_1"), signature="valid"))
        await uc(HandleWebhookInput(payload=_payload(event_id="evt_1", tier="ENTERPRISE"), signature="valid"))
        assert len(fake_billing.fulfilled) == 1
        assert fake_billing.fulfilled[0][1] == PRO

    @pytest.mark.asyncio
    async def test_invalid_signature_rejected(self, uc, fake_billing) -> None:
        result = await uc(HandleWebhookInput(payload=_payload(), signature="tampered"))

        assert isinstance(result, Err)
        assert result.error is AppError.INVALID_INPUT
        assert fake_billing.fulfilled == []


class TestRefundHandling:
    @pytest.mark.asyncio
    async def test_refund_downgrades_tenant(self, uc, fake_billing) -> None:
        result = await uc(
            HandleWebhookInput(payload=_payload(event_id="evt_2", event_type="charge.refunded"), signature="valid")
        )

        assert isinstance(result, Ok)
        assert result.value.tier == TenantTier.FREE
        assert fake_billing.refunded == [(TENANT, "evt_2")]
        assert fake_billing.fulfilled == []

    @pytest.mark.asyncio
    async def test_refund_replay_not_duplicated(self, uc, fake_billing) -> None:
        await uc(
            HandleWebhookInput(payload=_payload(event_id="evt_2", event_type="charge.refunded"), signature="valid")
        )
        second = await uc(
            HandleWebhookInput(payload=_payload(event_id="evt_2", event_type="charge.refunded"), signature="valid")
        )
        assert second.is_ok() and second.value.replayed is True
        assert len(fake_billing.refunded) == 1


class TestFailureEvents:
    @pytest.mark.asyncio
    async def test_payment_failed_recorded_without_tier_change(self, uc, fake_billing) -> None:
        result = await uc(
            HandleWebhookInput(
                payload=_payload(event_id="evt_3", event_type="invoice.payment_failed"), signature="valid"
            )
        )

        assert isinstance(result, Ok)
        assert result.value.event_type == "invoice.payment_failed"
        # No fulfilment/refund side-effect for failure events.
        assert fake_billing.fulfilled == []
        assert fake_billing.refunded == []

    @pytest.mark.asyncio
    async def test_unknown_event_type_rejected(self, uc, fake_billing) -> None:
        result = await uc(
            HandleWebhookInput(payload=_payload(event_id="evt_4", event_type="mystery.event"), signature="valid")
        )
        assert isinstance(result, Err)
        assert result.error is AppError.INVALID_INPUT


class TestLedgerEdgeCases:
    @pytest.mark.asyncio
    async def test_missing_event_id_rejected(self, uc, fake_billing) -> None:
        payload = json.dumps({"event_type": "checkout.session.completed"}).encode()
        result = await uc(HandleWebhookInput(payload=payload, signature="valid"))
        assert isinstance(result, Err)
        assert result.error is AppError.INVALID_INPUT
