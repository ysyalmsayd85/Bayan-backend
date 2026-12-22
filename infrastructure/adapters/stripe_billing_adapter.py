"""Stripe billing adapter — real PSP integration (P1-2).

Implements the full :class:`BillingPort` surface over Stripe's REST API:

- ``create_checkout``         → POST /v1/checkout/sessions (subscription mode)
- ``verify_webhook``          → HMAC-SHA256 signature check using the
  ``Stripe-Signature`` ``t=<ts>,v1=<sig>`` scheme, then maps the Stripe
  event payload into a normalised :class:`WebhookEvent`.
- ``fulfill_subscription``    → idempotently applies a tier to the tenant
  (setting an already-set tier is a no-op, so a lost-ledger replay is safe).
- ``refund_subscription``     → downgrades the tenant to FREE.

Idempotency at the webhook layer is provided by the ``billing_events``
ledger (unique ``(provider, provider_event_id)``); the use case performs
fulfilment *before* recording so a failure between the two steps is naturally
retried by Stripe without a permanent "phantom fulfilled" state.
"""

from __future__ import annotations

import dataclasses
import hashlib
import hmac
import json
import logging
from datetime import UTC, datetime

import httpx

from application.ports.external.billing_port import (
    BillingPort,
    CheckoutSession,
    TierInfo,
    WebhookEvent,
)
from application.ports.repositories.tenant_repo import TenantRepo
from config.billing_settings import StripeBillingSettings
from domain.value_objects.tenant_tier import TenantTier
from shared.errors import AppError
from shared.ids import TenantId
from shared.result import Err, Ok, Result

_REFUND_EVENTS_FOR_TIER_DEFAULT = {"charge.refunded", "customer.subscription.deleted"}

logger = logging.getLogger(__name__)

_STRIPE_API_BASE = "https://api.stripe.com"


class _StripeSignatureError(Exception):
    pass


class StripeBillingAdapter(BillingPort):
    """Production billing adapter speaking the Stripe REST API."""

    def __init__(
        self,
        tenant_repo: TenantRepo,
        settings: StripeBillingSettings,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._tenant_repo = tenant_repo
        self._settings = settings
        self._http = http_client or httpx.AsyncClient(
            base_url=_STRIPE_API_BASE,
            headers={
                "Authorization": f"Bearer {settings.secret_key}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            timeout=15.0,
        )
        self._owns_client = http_client is None

    async def aclose(self) -> None:
        if self._owns_client:
            await self._http.aclose()

    # ── Tier lookup ──────────────────────────────────────────────────────
    async def select_tier(self, tenant_id: TenantId, tier: TenantTier) -> Result[TenantTier, AppError]:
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

    async def get_current_tier(self, tenant_id: TenantId) -> Result[TenantTier, AppError]:
        return await self._get_tier(tenant_id)

    async def _get_tier(self, tenant_id: TenantId) -> Result[TenantTier, AppError]:
        match await self._tenant_repo.get_by_id(tenant_id):
            case Ok(tenant):
                return Ok(TenantTier(tenant.tier))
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

    async def list_available_tiers(self) -> Result[list[TierInfo], AppError]:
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

    # ── Payment lifecycle ────────────────────────────────────────────────
    async def create_checkout(self, tenant_id: TenantId, tier: TenantTier) -> Result[CheckoutSession, AppError]:
        price_id = self._settings.price_ids.get(tier.value, "")
        if not price_id:
            logger.error("[Stripe.create_checkout] no configured price for tier=%s", tier.value)
            return Err(AppError.INVALID_INPUT)
        form = {
            "mode": "subscription",
            "client_reference_id": str(tenant_id),
            "success_url": self._settings.success_url,
            "cancel_url": self._settings.cancel_url,
            "metadata[tier]": tier.value,
            "metadata[tenant_id]": str(tenant_id),
            "subscription_data[metadata][tenant_id]": str(tenant_id),
            "subscription_data[metadata][tier]": tier.value,
            "line_items[0][price]": price_id,
            "line_items[0][quantity]": "1",
        }
        try:
            resp = await self._http.post(
                "/v1/checkout/sessions",
                data=form,
                headers={"Authorization": f"Bearer {self._settings.secret_key}"},
            )
            if resp.status_code >= 400:
                logger.error("[Stripe.create_checkout] HTTP %s: %s", resp.status_code, resp.text[:500])
                return Err(AppError.EXTERNAL_ERROR)
            body = resp.json()
            session_id = body.get("id", "")
            url = body.get("url", "")
            if not session_id or not url:
                return Err(AppError.EXTERNAL_ERROR)
            created = body.get("expires_at") or 0
            expires = datetime.fromtimestamp(int(created), tz=UTC).isoformat() if created else ""
            return Ok(
                CheckoutSession(
                    provider="stripe",
                    session_id=session_id,
                    url=url,
                    expires_at=expires,
                )
            )
        except httpx.HTTPError as exc:
            logger.error("[Stripe.create_checkout] transport error: %s", exc)
            return Err(AppError.UNAVAILABLE)

    def _verify_signature(self, payload: bytes, signature_header: str, secret: str) -> str:
        """Verify a ``Stripe-Signature`` header and return the signed payload timestamp.

        Raises
        ------
        _StripeSignatureError
            If the header is malformed, the timestamp is outside the tolerance
            window, or the HMAC does not match.
        """
        try:
            parts = dict(p.split("=") for p in signature_header.split(","))
        except ValueError as exc:
            raise _StripeSignatureError("malformed signature header") from exc
        timestamp = parts.get("t")
        signature = parts.get("v1")
        if not timestamp or not signature:
            raise _StripeSignatureError("missing timestamp or signature")
        now_ts = int(datetime.now(tz=UTC).timestamp())
        ts = int(timestamp)
        if abs(now_ts - ts) > self._settings.webhook_tolerance_seconds:
            raise _StripeSignatureError("signature timestamp outside tolerance window")
        signed_payload = f"{timestamp}.{payload.decode('utf-8')}"
        expected = hmac.new(
            secret.encode("utf-8"),
            signed_payload.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(expected, signature):
            raise _StripeSignatureError("signature mismatch")
        return timestamp

    async def _fetch_subscription(self, subscription_id: str) -> dict | None:
        if not subscription_id:
            return None
        try:
            resp = await self._http.get(
                f"/v1/subscriptions/{subscription_id}",
                headers={"Authorization": f"Bearer {self._settings.secret_key}"},
            )
            if resp.status_code >= 400:
                logger.warning(
                    "[Stripe.verify_webhook] subscription lookup failed id=%s status=%s",
                    subscription_id,
                    resp.status_code,
                )
                return None
            body = resp.json()
            return body if isinstance(body, dict) else None
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("[Stripe.verify_webhook] subscription lookup error id=%s: %s", subscription_id, exc)
            return None

    @staticmethod
    def _extract_subscription_id(data_obj: dict) -> str:
        sub = data_obj.get("subscription")
        if isinstance(sub, str):
            return sub
        if isinstance(sub, dict):
            sid = sub.get("id")
            return sid if isinstance(sid, str) else ""
        parent = data_obj.get("parent")
        if isinstance(parent, dict):
            sub_details = parent.get("subscription_details")
            if isinstance(sub_details, dict):
                sid = sub_details.get("subscription")
                return sid if isinstance(sid, str) else ""
        return ""

    async def verify_webhook(self, payload: bytes, signature: str) -> Result[WebhookEvent, AppError]:
        try:
            self._verify_signature(payload, signature, self._settings.webhook_secret)
        except (_StripeSignatureError, ValueError) as exc:
            logger.warning("[Stripe.verify_webhook] rejected: %s", exc)
            return Err(AppError.INVALID_INPUT)
        try:
            event = json.loads(payload.decode("utf-8"))
        except ValueError:
            return Err(AppError.INVALID_INPUT)

        event_type = event.get("type", "")
        if event_type not in {
            "checkout.session.completed",
            "invoice.paid",
            "invoice.payment_failed",
            "charge.refunded",
            "charge.failed",
            "customer.subscription.deleted",
        }:
            return Err(AppError.INVALID_INPUT)

        data_obj = event.get("data", {}).get("object", {}) or {}
        metadata = data_obj.get("metadata", {}) or {}
        if not isinstance(metadata, dict):
            metadata = {}

        tenant_raw = data_obj.get("client_reference_id") or metadata.get("tenant_id") or ""
        tier_raw = metadata.get("tier")

        subscription_id = self._extract_subscription_id(data_obj)
        subscription_obj: dict | None = None
        if (
            not tenant_raw or (tier_raw is None and event_type not in _REFUND_EVENTS_FOR_TIER_DEFAULT)
        ) and subscription_id:
            # For invoice/refund events, resolve subscription metadata when missing.
            # (We avoid network when metadata is already complete.)
            subscription_obj = await self._fetch_subscription(subscription_id)

        if not tenant_raw and subscription_obj:
            sub_meta = subscription_obj.get("metadata", {}) or {}
            if isinstance(sub_meta, dict):
                tenant_raw = sub_meta.get("tenant_id") or ""
        if tier_raw is None and subscription_obj:
            sub_meta = subscription_obj.get("metadata", {}) or {}
            if isinstance(sub_meta, dict) and sub_meta.get("tier") is not None:
                tier_raw = sub_meta.get("tier")

        try:
            tenant_id = TenantId(str(tenant_raw))
        except ValueError:
            logger.warning(
                "[Stripe.verify_webhook] missing/invalid tenant for event=%s type=%s", event.get("id"), event_type
            )
            return Err(AppError.INVALID_INPUT)

        refunded = event_type == "charge.refunded" or bool(data_obj.get("refunded"))
        is_refund_or_cancel = event_type == "customer.subscription.deleted" or refunded
        if is_refund_or_cancel:
            tier = TenantTier.FREE
        else:
            if tier_raw is None or str(tier_raw).strip() == "":
                # Failure events are recorded but do not mutate tier; missing tier is tolerable.
                if event_type in {"invoice.payment_failed", "charge.failed"}:
                    tier = TenantTier.FREE
                else:
                    # Never silently downgrade a paid/success event tier to FREE.
                    logger.warning(
                        "[Stripe.verify_webhook] missing tier metadata for event=%s type=%s tenant=%s",
                        event.get("id"),
                        event_type,
                        tenant_id,
                    )
                    return Err(AppError.INVALID_INPUT)
            else:
                try:
                    tier = TenantTier(str(tier_raw))
                except ValueError:
                    logger.warning(
                        "[Stripe.verify_webhook] invalid tier metadata for event=%s type=%s tier=%s",
                        event.get("id"),
                        event_type,
                        tier_raw,
                    )
                    return Err(AppError.INVALID_INPUT)

        return Ok(
            WebhookEvent(
                event_type=event_type,
                provider="stripe",
                provider_event_id=event.get("id", ""),
                tenant_id=tenant_id,
                tier=tier,
                amount_cents=int(
                    data_obj.get("amount_total") or data_obj.get("amount_paid") or data_obj.get("amount") or 0
                ),
                currency=data_obj.get("currency", "usd"),
                raw=event,
            )
        )

    async def fulfill_subscription(
        self, tenant_id: TenantId, tier: TenantTier, provider_event_id: str
    ) -> Result[TenantTier, AppError]:
        return await self.select_tier(tenant_id, tier)

    async def refund_subscription(self, tenant_id: TenantId, provider_event_id: str) -> Result[TenantTier, AppError]:
        return await self.select_tier(tenant_id, TenantTier.FREE)
