"""Remove a browser Web Push subscription (F5).

application/use_cases/notifications/push_unsubscribe_uc.py
───────────────────────────────────────────────────────────
Idempotent removal (missing endpoint is treated as success) so unsubscribe
replays from the client are harmless.
"""

from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.push_subscription_repo import PushSubscriptionRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Ok, Result


@dataclass(frozen=True)
class UnsubscribePushInput:
    user_id: UserId
    endpoint: str


class UnsubscribePushUseCase:
    def __init__(self, subscription_repo: PushSubscriptionRepo) -> None:
        self._subscription_repo = subscription_repo

    async def __call__(self, input_dto: UnsubscribePushInput) -> Result[None, AppError]:
        result = await self._subscription_repo.remove(input_dto.user_id, input_dto.endpoint)
        if result.is_err() and result.unwrap_err() == AppError.NOT_FOUND:
            return Ok(None)
        return result
