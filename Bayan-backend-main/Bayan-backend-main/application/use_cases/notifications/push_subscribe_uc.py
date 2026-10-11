"""Register a browser Web Push subscription (F5).

application/use_cases/notifications/push_subscribe_uc.py
─────────────────────────────────────────────────────────
Idempotent: re-subscribing with an existing endpoint refreshes the keys
instead of raising a conflict.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from application.ports.repositories.push_subscription_repo import PushSubscriptionRepo
from domain.entities.push_subscription import PushSubscription
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Result


@dataclass(frozen=True)
class SubscribePushInput:
    user_id: UserId
    endpoint: str
    p256dh: str
    auth: str


class SubscribePushUseCase:
    def __init__(self, subscription_repo: PushSubscriptionRepo) -> None:
        self._subscription_repo = subscription_repo

    async def __call__(self, input_dto: SubscribePushInput) -> Result[PushSubscription, AppError]:
        subscription = PushSubscription(
            id=uuid.uuid4().hex,
            user_id=input_dto.user_id,
            endpoint=input_dto.endpoint,
            p256dh=input_dto.p256dh,
            auth=input_dto.auth,
        )
        return await self._subscription_repo.add(subscription)
