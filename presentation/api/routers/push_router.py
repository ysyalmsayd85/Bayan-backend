"""presentation/api/routers/push_router.py.

HTTP router for browser Web Push subscriptions (F5).
─────────────────────────────────────────────────────

Endpoints
─────────
POST   /users/me/notifications/push/subscribe    — register the browser's
                                                  PushSubscription for the
                                                  current user
DELETE /users/me/notifications/push/subscribe    — unregister a subscription
                                                  (idempotent; body carries
                                                  the endpoint)
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends

from application.use_cases.notifications.push_subscribe_uc import (
    SubscribePushInput,
    SubscribePushUseCase,
)
from application.use_cases.notifications.push_unsubscribe_uc import (
    UnsubscribePushInput,
    UnsubscribePushUseCase,
)
from presentation.api.auth_deps import get_current_user
from presentation.api.dependencies import get_container, http_error, resolve_dep
from presentation.api.schemas.push_schema import (
    PushSubscriptionIn,
    PushSubscriptionOut,
    PushUnsubscribeIn,
)
from shared.ids import UserId

logger = logging.getLogger("bayan.api.push")

router = APIRouter(prefix="/users/me/notifications/push", tags=["push-notifications"])


# ── Dependency providers ────────────────────────────────────────────────────


def get_subscribe_uc(container: object = Depends(get_container)) -> SubscribePushUseCase:
    return resolve_dep(container, SubscribePushUseCase, "SubscribePushUseCase")


def get_unsubscribe_uc(container: object = Depends(get_container)) -> UnsubscribePushUseCase:
    return resolve_dep(container, UnsubscribePushUseCase, "UnsubscribePushUseCase")


# ── Endpoints ───────────────────────────────────────────────────────────────


@router.post("/subscribe", response_model=PushSubscriptionOut, status_code=201)
async def subscribe_push(
    body: PushSubscriptionIn,
    current_user: UserId = Depends(get_current_user),
    uc: SubscribePushUseCase = Depends(get_subscribe_uc),
) -> PushSubscriptionOut:
    result = await uc(
        SubscribePushInput(
            user_id=current_user,
            endpoint=body.endpoint,
            p256dh=body.p256dh,
            auth=body.auth,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())

    subscription = result.unwrap()
    return PushSubscriptionOut(
        endpoint=subscription.endpoint,
        p256dh=subscription.p256dh,
        auth=subscription.auth,
        created_at=subscription.created_at,
    )


@router.delete("/subscribe", status_code=200)
async def unsubscribe_push(
    body: PushUnsubscribeIn,
    current_user: UserId = Depends(get_current_user),
    uc: UnsubscribePushUseCase = Depends(get_unsubscribe_uc),
) -> dict:
    result = await uc(UnsubscribePushInput(user_id=current_user, endpoint=str(body.endpoint)))
    if result.is_err():
        raise http_error(result.unwrap_err())
    return {"ok": True}
