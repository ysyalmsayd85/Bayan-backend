"""Outbound Port — Billing / Subscription Gateway.

P1-2: Replaces the mock-only design with a real PSP (Stripe).
The three TierInfo methods are retained for backward compat with the
Quota/current-plan use cases; new charge/webhook/refund methods are the
production fulfilment surface.

Idempotency contracts
─────────────────────
- ``fulfill_subscription`` / ``refund_subscription`` take a
  ``provider_event_id`` (the PSP's event/idempotency id).  Implementations
  MUST dedupe on that key so a replayed webhook fulfils exactly once.
- ``verify_webhook`` cryptographically verifies the PSP signature and
  returns a structured :class:`WebhookEvent`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Protocol, runtime_checkable

from domain.value_objects.tenant_tier import TenantTier
from shared.errors import AppError
from shared.ids import TenantId
from shared.result import Result

__all__ = ["BillingPort", "CheckoutSession", "TierInfo", "WebhookEvent"]


@dataclass(frozen=True, slots=True, kw_only=True)
class TierInfo:
    """Describes a single subscription tier and its resource limits."""

    tier: TenantTier
    max_books: int
    max_users: int
    api_rate_per_minute: int
    harvester_priority: int


@dataclass(frozen=True, slots=True, kw_only=True)
class CheckoutSession:
    """A PSP checkout / payment session created for a tenant."""

    provider: str
    session_id: str
    url: str
    expires_at: str = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class WebhookEvent:
    """Normalised PSP webhook event after signature verification."""

    event_type: Literal[
        "checkout.session.completed",
        "invoice.paid",
        "invoice.payment_failed",
        "charge.refunded",
        "charge.failed",
        "customer.subscription.deleted",
    ]
    provider: str
    provider_event_id: str
    tenant_id: TenantId
    tier: TenantTier = TenantTier.FREE
    amount_cents: int = 0
    currency: str = "usd"
    raw: dict = field(default_factory=dict)


@runtime_checkable
class BillingPort(Protocol):
    """Outbound port for subscription-tier management and payment fulfilment.

    Implementations
    ───────────────
    ``MockBillingAdapter`` (dev flag)
        Simulated adapter that stores tier info directly in ``TenantRepo``.
    ``StripeBillingAdapter`` (production)
        Real PSP adapter speaking the Stripe REST API over HTTP with
        HMAC webhook signature verification and DB-backed idempotency.
    """

    # ── Tier lookup (shared by quota / current-plan use cases) ──────────
    async def select_tier(self, tenant_id: TenantId, tier: TenantTier) -> Result[TenantTier, AppError]: ...

    async def get_current_tier(self, tenant_id: TenantId) -> Result[TenantTier, AppError]: ...

    async def list_available_tiers(self) -> Result[list[TierInfo], AppError]: ...

    # ── Payment lifecycle (P1-2) ────────────────────────────────────────
    async def create_checkout(self, tenant_id: TenantId, tier: TenantTier) -> Result[CheckoutSession, AppError]: ...

    async def verify_webhook(self, payload: bytes, signature: str) -> Result[WebhookEvent, AppError]: ...

    async def fulfill_subscription(
        self, tenant_id: TenantId, tier: TenantTier, provider_event_id: str
    ) -> Result[TenantTier, AppError]: ...

    async def refund_subscription(
        self, tenant_id: TenantId, provider_event_id: str
    ) -> Result[TenantTier, AppError]: ...
