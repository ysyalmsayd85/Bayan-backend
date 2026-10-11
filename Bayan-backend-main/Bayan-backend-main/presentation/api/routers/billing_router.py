"""presentation/api/routers/billing_router.py — Billing API endpoints.

SaaS Transformation — Phase 1
    S3  (Mock Billing Port & Adapter)
    S12 (P1-2 real billing: checkout + verified webhook + idempotent fulfilment)

Endpoints
---------
GET    /billing/tiers        → list available subscription tiers
POST   /billing/select       → select / upgrade a tier for the current tenant
GET    /billing/current      → get the current plan + limits
POST   /billing/checkout     → create a PSP checkout session for a tier
POST   /billing/webhook      → PSP webhook (raw body + Stripe-Signature header)
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request

from application.use_cases.billing.create_checkout_uc import CreateCheckoutInput, CreateCheckoutUseCase
from application.use_cases.billing.get_billing_history_uc import (
    GetBillingHistoryInput,
    GetBillingHistoryUseCase,
)
from application.use_cases.billing.get_current_plan_uc import (
    GetCurrentPlanUseCase,
)
from application.use_cases.billing.handle_webhook_uc import HandleWebhookInput, HandleWebhookUseCase
from application.use_cases.billing.list_available_tiers_uc import ListAvailableTiersUseCase
from application.use_cases.billing.select_tier_uc import SelectTierInput, SelectTierUseCase
from presentation.api.auth_deps import get_current_user
from presentation.api.dependencies import (
    get_current_plan_uc,
    get_list_tiers_uc,
    get_select_tier_uc,
    http_error,
)
from presentation.api.deps_billing_profile import (
    get_billing_history_uc,
    get_create_checkout_uc,
    get_handle_webhook_uc,
)
from presentation.api.schemas.billing_schema import (
    BillingEventOut,
    BillingHistoryOut,
    CheckoutIn,
    CheckoutOut,
    CurrentPlanOut,
    SelectTierIn,
    SelectTierOut,
    TierOut,
    WebhookOut,
)
from shared.errors import AppError
from shared.ids import TenantId, mk_tenant_id
from shared.result import Ok

logger = logging.getLogger("bayan.api.billing")
router = APIRouter(prefix="/billing", tags=["billing"])


async def require_billing_tenant(
    request: Request,
    _: object = Depends(get_current_user),
) -> TenantId:
    """Require authentication and return the tenant bound to the JWT.

    Security (A1 — tenant-hopping / IDOR fix):
    ------------------------------------------
    The old dependency derived the billing tenant from ``TenantContext``,
    which an unauthenticated caller could influence via the ``X-Tenant-ID``
    header (TenantResolverMiddleware honours that header with only a log
    warning).  This dependency instead:

      1. Requires a valid JWT (``get_current_user``), which also propagates
         the ``tenant_id`` claim onto ``request.state.tenant_id``.
      2. Uses the JWT-issued tenant as the authoritative billing tenant.
      3. Rejects any ``X-Tenant-ID`` that differs from the JWT tenant with
         403 — blocking attempts to operate on another tenant's billing.
    """
    jwt_tenant = getattr(request.state, "tenant_id", None)
    if jwt_tenant is None:
        raise HTTPException(
            status_code=403,
            detail={"detail": "Account is not bound to a tenant.", "code": "PERMISSION_DENIED"},
        )

    header_tenant = request.headers.get("X-Tenant-ID")
    if header_tenant:
        try:
            provided = mk_tenant_id(header_tenant)
        except ValueError:
            provided = None
        if provided is not None and provided != jwt_tenant:
            raise HTTPException(
                status_code=403,
                detail={
                    "detail": "Cannot access another tenant's billing.",
                    "code": "PERMISSION_DENIED",
                },
            )

    return TenantId(jwt_tenant)


@router.get("/tiers", response_model=list[TierOut])
async def list_tiers(
    uc: ListAvailableTiersUseCase = Depends(get_list_tiers_uc),
) -> list[TierOut]:
    result = await uc()
    match result:
        case Ok(tiers):
            return [
                TierOut(
                    tier=t.tier,
                    max_books=t.max_books,
                    max_users=t.max_users,
                    api_rate_per_minute=t.api_rate_per_minute,
                    harvester_priority=t.harvester_priority,
                )
                for t in tiers
            ]
        case _:
            raise http_error(AppError.INTERNAL, detail="Failed to list tiers")


@router.post("/select", response_model=SelectTierOut)
async def select_tier(
    body: SelectTierIn,
    tenant_id: TenantId = Depends(require_billing_tenant),
    uc: SelectTierUseCase = Depends(get_select_tier_uc),
) -> SelectTierOut:
    result = await uc(SelectTierInput(tenant_id=tenant_id, tier=body.tier))
    match result:
        case Ok(tier):
            return SelectTierOut(tenant_id=str(tenant_id), tier=tier)
        case _:
            raise http_error(AppError.INVALID_INPUT, detail="Failed to select tier")


@router.get("/current", response_model=CurrentPlanOut)
async def current_plan(
    tenant_id: TenantId = Depends(require_billing_tenant),
    uc: GetCurrentPlanUseCase = Depends(get_current_plan_uc),
) -> CurrentPlanOut:
    result = await uc(tenant_id)
    match result:
        case Ok(plan):
            return CurrentPlanOut(
                tenant_id=str(plan.tenant_id),
                tier=plan.tier,
                limits=TierOut(
                    tier=plan.limits.tier,
                    max_books=plan.limits.max_books,
                    max_users=plan.limits.max_users,
                    api_rate_per_minute=plan.limits.api_rate_per_minute,
                    harvester_priority=plan.limits.harvester_priority,
                ),
            )
        case _:
            raise http_error(AppError.NOT_FOUND, detail="Tenant not found")


@router.post("/checkout", response_model=CheckoutOut)
async def create_checkout(
    body: CheckoutIn,
    tenant_id: TenantId = Depends(require_billing_tenant),
    uc: CreateCheckoutUseCase = Depends(get_create_checkout_uc),
) -> CheckoutOut:
    result = await uc(CreateCheckoutInput(tenant_id=tenant_id, tier=body.tier))
    match result:
        case Ok(session):
            return CheckoutOut(
                provider=session.provider,
                session_id=session.session_id,
                checkout_url=session.url,
                expires_at=session.expires_at,
            )
        case _:
            raise http_error(AppError.UNAVAILABLE, detail="Could not create checkout session")


@router.get("/history", response_model=BillingHistoryOut)
async def billing_history(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    tenant_id: TenantId = Depends(require_billing_tenant),
    uc: GetBillingHistoryUseCase = Depends(get_billing_history_uc),
) -> BillingHistoryOut:
    result = await uc(
        GetBillingHistoryInput(
            tenant_id=tenant_id,
            page=page,
            page_size=page_size,
        )
    )
    match result:
        case Ok(out):
            return BillingHistoryOut(
                events=[
                    BillingEventOut(
                        id=e.id,
                        provider=e.provider,
                        provider_event_id=e.provider_event_id,
                        event_type=e.event_type,
                        tier=e.tier,
                        amount_cents=e.amount_cents,
                        currency=e.currency,
                        status=e.status,
                        created_at=e.created_at,
                    )
                    for e in out.events
                ],
                total=out.total,
                page=page,
                page_size=page_size,
            )
        case _:
            raise http_error(AppError.INTERNAL, detail="Failed to load billing history")


@router.post("/webhook", response_model=WebhookOut)
async def billing_webhook(
    request: Request,
    stripe_signature: str | None = Header(default=None, alias="Stripe-Signature"),
    uc: HandleWebhookUseCase = Depends(get_handle_webhook_uc),
) -> WebhookOut:
    """Process a PSP webhook. Public endpoint — validated by signature only."""
    payload = await request.body()
    result = await uc(HandleWebhookInput(payload=payload, signature=stripe_signature or ""))
    match result:
        case Ok(outcome):
            return WebhookOut(
                event_id=outcome.event_id,
                provider=outcome.provider,
                event_type=outcome.event_type,
                replayed=outcome.replayed,
                tenant_id=str(outcome.tenant_id) if outcome.tenant_id else None,
                tier=outcome.tier,
            )
        case _:
            raise http_error(AppError.INVALID_INPUT, detail="Webhook verification failed")
