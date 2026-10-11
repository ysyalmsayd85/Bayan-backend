"""Tests for the P1-2 billing endpoints (checkout / webhook)."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.ports.external.billing_port import CheckoutSession
from application.use_cases.billing.create_checkout_uc import CreateCheckoutUseCase
from application.use_cases.billing.handle_webhook_uc import HandleWebhookOutput, HandleWebhookUseCase
from domain.value_objects.tenant_tier import TenantTier
from presentation.api.deps_billing_profile import (
    get_create_checkout_uc,
    get_handle_webhook_uc,
)
from presentation.api.routers.billing_router import require_billing_tenant, router
from shared.errors import AppError
from shared.ids import TenantId
from shared.result import Err, Ok

TEST_TENANT = TenantId("test-tenant")


@pytest.fixture
def mock_create_checkout_uc() -> AsyncMock:
    return AsyncMock(spec=CreateCheckoutUseCase)


@pytest.fixture
def mock_handle_webhook_uc() -> AsyncMock:
    return AsyncMock(spec=HandleWebhookUseCase)


@pytest.fixture
def app(
    mock_create_checkout_uc: AsyncMock,
    mock_handle_webhook_uc: AsyncMock,
) -> FastAPI:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_create_checkout_uc] = lambda: mock_create_checkout_uc
    app.dependency_overrides[get_handle_webhook_uc] = lambda: mock_handle_webhook_uc
    # A1: authenticated, tenant-scoped billing dependency (was _require_tenant_container).
    app.dependency_overrides[require_billing_tenant] = lambda: TEST_TENANT
    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


class TestCreateCheckout:
    def test_checkout_ok(self, client: TestClient, mock_create_checkout_uc: AsyncMock) -> None:
        session = CheckoutSession(provider="stripe", session_id="cs_123", url="https://checkout.stripe.test/x")
        mock_create_checkout_uc.return_value = Ok(session)

        resp = client.post("/billing/checkout", json={"tier": "PRO"})

        assert resp.status_code == 200
        data = resp.json()
        assert data["provider"] == "stripe"
        assert data["session_id"] == "cs_123"
        assert data["url"] == "https://checkout.stripe.test/x"

    def test_checkout_error(self, client: TestClient, mock_create_checkout_uc: AsyncMock) -> None:
        mock_create_checkout_uc.return_value = Err(AppError.UNAVAILABLE)

        resp = client.post("/billing/checkout", json={"tier": "PRO"})
        assert resp.status_code in (400, 500, 503)


class TestWebhook:
    def test_webhook_ok(self, client: TestClient, mock_handle_webhook_uc: AsyncMock) -> None:
        outcome = HandleWebhookOutput(
            event_id="evt_123",
            provider="stripe",
            event_type="checkout.session.completed",
            replayed=False,
            tenant_id=TEST_TENANT,
            tier=TenantTier.PRO,
        )
        mock_handle_webhook_uc.return_value = Ok(outcome)

        resp = client.post(
            "/billing/webhook",
            content=b'{"type": "checkout.session.completed"}',
            headers={"Stripe-Signature": "t=1,v1=abc"},
        )

        assert resp.status_code == 200
        data = resp.json()
        assert data["event_id"] == "evt_123"
        assert data["replayed"] is False
        assert data["tier"] == "PRO"

    def test_webhook_replayed(self, client: TestClient, mock_handle_webhook_uc: AsyncMock) -> None:
        outcome = HandleWebhookOutput(
            event_id="evt_123", provider="stripe", event_type="checkout.session.completed", replayed=True
        )
        mock_handle_webhook_uc.return_value = Ok(outcome)

        resp = client.post(
            "/billing/webhook",
            content=b'{"type": "checkout.session.completed"}',
            headers={"Stripe-Signature": "t=1,v1=abc"},
        )

        assert resp.status_code == 200
        assert resp.json()["replayed"] is True
        assert resp.json()["tier"] is None

    def test_webhook_invalid_signature(self, client: TestClient, mock_handle_webhook_uc: AsyncMock) -> None:
        mock_handle_webhook_uc.return_value = Err(AppError.INVALID_INPUT)

        resp = client.post(
            "/billing/webhook",
            content=b"{}",
            headers={"Stripe-Signature": "t=1,v1=bad"},
        )
        assert resp.status_code in (400, 401, 500)
