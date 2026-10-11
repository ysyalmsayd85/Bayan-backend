"""config/billing_settings.py — Pydantic settings for billing subsystem.

SaaS Transformation — Phase 1
    S3  (Mock Billing Port & Adapter)
    S12 (P1-2 real billing: Stripe checkout + webhook + idempotent fulfilment)
"""

from __future__ import annotations

from typing import Annotated

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_StripePriceIds = Annotated[
    dict[str, str],
    Field(description="Mapping of tier value (FREE|BASIC|PRO|ENTERPRISE) to Stripe Price id"),
]


class BillingSettings(BaseSettings):
    """Settings that control billing-specific behaviour."""

    mock_billing_enabled: bool = False
    """When True the MockBillingAdapter is used; when False a real adapter
    (e.g. StripeBillingAdapter) would be wired instead. Default is False to
    fail-closed in production — set BILLING_MOCK_BILLING_ENABLED=true for dev."""

    model_config = SettingsConfigDict(env_prefix="BILLING_", extra="ignore")


class StripeBillingSettings(BaseSettings):
    """Stripe connection settings for the production billing adapter (P1-2)."""

    secret_key: str = ""
    """Stripe secret key (sk_live_... / sk_test_...)."""

    webhook_secret: str = ""
    """Stripe webhook signing secret (whsec_...) used to verify payloads."""

    success_url: str = ""
    cancel_url: str = ""

    price_ids: _StripePriceIds = {}
    """Stripe Price ids per tier value, e.g. {"PRO": "price_..."}."""

    webhook_tolerance_seconds: int = 300
    """Reject webhooks whose timestamp is older than this many seconds."""

    model_config = SettingsConfigDict(env_prefix="BILLING_STRIPE_", extra="ignore")
