"""Unit tests for StripeBillingAdapter — webhook signature verification + checkout.

Validates the exact Stripe ``t=<ts>,v1=<sig>`` HMAC scheme without any real
network calls (httpx MockTransport for the checkout request).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl

import httpx
import pytest

from config.billing_settings import StripeBillingSettings
from domain.value_objects.tenant_tier import TenantTier
from infrastructure.adapters.stripe_billing_adapter import StripeBillingAdapter
from shared.ids import TenantId
from shared.result import Err, Ok

SECRET = "whsec_test_" + "x" * 24
TENANT = TenantId("tenant-456")


def _settings(**overrides) -> StripeBillingSettings:
    base = {
        "secret_key": "sk_test_123",
        "webhook_secret": SECRET,
        "success_url": "https://app.example/success",
        "cancel_url": "https://app.example/cancel",
        "webhook_tolerance_seconds": 300,
    }
    base.update(overrides)
    return StripeBillingSettings(**base)


def _sign(payload: bytes, secret: str = SECRET, timestamp: int | None = None) -> str:
    ts = timestamp if timestamp is not None else int(time.time())
    signed = f"{ts}.{payload.decode('utf-8')}"
    dig = hmac.new(secret.encode(), signed.encode(), hashlib.sha256).hexdigest()
    return f"t={ts},v1={dig}"


def _checkout_event() -> bytes:
    return json.dumps(
        {
            "id": "evt_checkout_1",
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "client_reference_id": str(TENANT),
                    "metadata": {"tier": "PRO", "tenant_id": str(TENANT)},
                    "amount_total": 1999,
                    "currency": "usd",
                }
            },
        }
    ).encode()


@pytest.fixture
async def adapter() -> StripeBillingAdapter:
    a = StripeBillingAdapter(tenant_repo=None, settings=_settings())  # type: ignore[arg-type]
    yield a
    await a.aclose()


class TestWebhookSignatureVerification:
    @pytest.mark.asyncio
    async def test_valid_signature_accepted(self, adapter: StripeBillingAdapter) -> None:
        payload = _checkout_event()
        result = await adapter.verify_webhook(payload, _sign(payload))

        assert isinstance(result, Ok)
        event = result.value
        assert event.provider == "stripe"
        assert event.event_type == "checkout.session.completed"
        assert event.tenant_id == TENANT
        assert event.tier == TenantTier.PRO
        assert event.amount_cents == 1999

    @pytest.mark.asyncio
    async def test_tampered_payload_rejected(self, adapter: StripeBillingAdapter) -> None:
        payload = _checkout_event()
        forged_payload = payload.replace(b"PRO", b"ENTERPRISE")
        # Sign the ORIGINAL payload but deliver the forged one.
        result = await adapter.verify_webhook(forged_payload, _sign(payload))

        assert isinstance(result, Err)
        assert result.error.name == "INVALID_INPUT"

    @pytest.mark.asyncio
    async def test_wrong_secret_rejected(self, adapter: StripeBillingAdapter) -> None:
        payload = _checkout_event()
        result = await adapter.verify_webhook(payload, _sign(payload, secret="whsec_corpse_0" * 3))

        assert isinstance(result, Err)
        assert result.error.name == "INVALID_INPUT"

    @pytest.mark.asyncio
    async def test_replay_window_rejects_stale_timestamp(self, adapter: StripeBillingAdapter) -> None:
        payload = _checkout_event()
        stale = int(time.time()) - 3600  # 1 hour ago — outside the 300s tolerance
        result = await adapter.verify_webhook(payload, _sign(payload, timestamp=stale))

        assert isinstance(result, Err)
        assert result.error.name == "INVALID_INPUT"

    @pytest.mark.asyncio
    async def test_replay_window_rejects_future_timestamp(self, adapter: StripeBillingAdapter) -> None:
        payload = _checkout_event()
        future = int(time.time()) + 3600  # 1 hour ahead — outside the 300s tolerance
        result = await adapter.verify_webhook(payload, _sign(payload, timestamp=future))

        assert isinstance(result, Err)
        assert result.error.name == "INVALID_INPUT"

    @pytest.mark.asyncio
    async def test_unknown_event_type_rejected(self, adapter: StripeBillingAdapter) -> None:
        payload = b'{"id": "evt_x", "type": "piggybank.bankrupted"}'
        result = await adapter.verify_webhook(payload, _sign(payload))

        assert isinstance(result, Err)
        assert result.error.name == "INVALID_INPUT"

    @pytest.mark.asyncio
    async def test_malformed_header_rejected(self, adapter: StripeBillingAdapter) -> None:
        result = await adapter.verify_webhook(_checkout_event(), "not-a-stripe-header")

        assert isinstance(result, Err)
        assert result.error.name == "INVALID_INPUT"

    @pytest.mark.asyncio
    async def test_refund_event_maps_to_free_tier(self, adapter: StripeBillingAdapter) -> None:
        payload = json.dumps(
            {
                "id": "evt_refund_1",
                "type": "charge.refunded",
                "data": {
                    "object": {
                        "client_reference_id": str(TENANT),
                        "metadata": {"tier": "PRO", "tenant_id": str(TENANT)},
                    }
                },
            }
        ).encode()
        result = await adapter.verify_webhook(payload, _sign(payload))

        assert isinstance(result, Ok)
        assert result.value.tier == TenantTier.FREE


class TestCreateCheckout:
    @pytest.mark.asyncio
    async def test_checkout_request_shape(self) -> None:
        seen: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["url"] = str(request.url)
            seen["method"] = request.method
            seen["auth"] = request.headers.get("Authorization", "")
            body = dict(parse_qsl(request.content.decode("utf-8")))
            seen["body"] = body
            return httpx.Response(
                200,
                json={
                    "id": "cs_test_1",
                    "url": "https://checkout.stripe.com/c/pay/cs_test_1",
                    "expires_at": int(time.time()) + 1800,
                },
            )

        transport = httpx.MockTransport(handler)
        s = _settings(price_ids={"PRO": "price_pro_1"})
        adapter = StripeBillingAdapter(
            tenant_repo=None,  # type: ignore[arg-type]
            settings=s,
            http_client=httpx.AsyncClient(transport=transport, base_url="https://api.stripe.com"),
        )

        result = await adapter.create_checkout(TENANT, TenantTier.PRO)

        assert isinstance(result, Ok)
        session = result.value
        assert session.session_id == "cs_test_1"
        assert session.url.startswith("https://checkout.stripe.com")
        assert seen["method"] == "POST"
        assert seen["auth"] == "Bearer sk_test_123"
        assert seen["body"]["client_reference_id"] == str(TENANT)
        assert seen["body"]["line_items[0][price]"] == "price_pro_1"
        assert seen["body"]["metadata[tier]"] == "PRO"

    @pytest.mark.asyncio
    async def test_checkout_missing_price_fails_closed(self) -> None:
        s = _settings()  # no price_ids configured
        adapter = StripeBillingAdapter(tenant_repo=None, settings=s)  # type: ignore[arg-type]

        result = await adapter.create_checkout(TENANT, TenantTier.BASIC)

        assert isinstance(result, Err)
        assert result.error.name == "INVALID_INPUT"

    @pytest.mark.asyncio
    async def test_checkout_transport_error(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(503, text="upstream down")

        transport = httpx.MockTransport(handler)
        adapter = StripeBillingAdapter(
            tenant_repo=None,  # type: ignore[arg-type]
            settings=_settings(price_ids={"PRO": "price_pro_1"}),
            http_client=httpx.AsyncClient(transport=transport, base_url="https://api.stripe.com"),
        )

        result = await adapter.create_checkout(TENANT, TenantTier.PRO)
        assert isinstance(result, Err)
