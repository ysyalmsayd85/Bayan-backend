"""Pydantic schemas for the billing API.

SaaS Transformation — Phase 1, S3 (Mock Billing Port & Adapter)
"""

from __future__ import annotations

from pydantic import BaseModel, Field, computed_field

from domain.value_objects.tenant_tier import TenantTier


class TierOut(BaseModel):
    """Serialised representation of a single subscription tier."""

    tier: TenantTier
    max_books: int
    max_users: int
    api_rate_per_minute: int
    harvester_priority: int


class SelectTierIn(BaseModel):
    """Request body for ``POST /billing/select``."""

    tier: TenantTier = Field(description="The tier to switch to (FREE / BASIC / PRO / ENTERPRISE)")


class SelectTierOut(BaseModel):
    """Response after successfully selecting a tier."""

    tenant_id: str
    tier: TenantTier


class CurrentPlanOut(BaseModel):
    """Response for ``GET /billing/current``."""

    tenant_id: str
    tier: TenantTier
    limits: TierOut


class CheckoutIn(BaseModel):
    """Request body for ``POST /billing/checkout``."""

    tier: TenantTier = Field(description="The tier to purchase (BASIC / PRO / ENTERPRISE)")


class CheckoutOut(BaseModel):
    """PSP checkout session created for ``POST /billing/checkout``.

    Stage 2.8 — the frontend contracts ``checkout_url``; ``url`` is kept as a
    serialized alias so older consumers keep working.
    """

    provider: str
    session_id: str
    checkout_url: str
    expires_at: str = ""

    @computed_field  # type: ignore[prop-decorator]  # mypy false positive on pydantic computed_field
    @property
    def url(self) -> str:
        return self.checkout_url


class BillingEventOut(BaseModel):
    """Serialised representation of a single ``billing_events`` row (Stage 2.7)."""

    id: str
    provider: str
    provider_event_id: str
    event_type: str
    tier: str
    amount_cents: int = 0
    currency: str = "usd"
    status: str = "processed"
    created_at: str = ""


class BillingHistoryOut(BaseModel):
    """Paginated billing events for the current tenant (Stage 2.7)."""

    events: list[BillingEventOut] = []
    total: int = 0
    page: int = 1
    page_size: int = 50


class WebhookOut(BaseModel):
    """Response confirming a webhook event was handled (P1-2)."""

    event_id: str
    provider: str
    event_type: str
    replayed: bool
    tenant_id: str | None = None
    tier: TenantTier | None = None
