from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.notification_repo import NotificationRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class DeleteNotificationInput:
    notification_id: str
    user_id: UserId


class DeleteNotificationUseCase:
    def __init__(self, notification_repo: NotificationRepo) -> None:
        self._notification_repo = notification_repo

    async def __call__(self, input_dto: DeleteNotificationInput) -> Result[None, AppError]:
        result = await self._notification_repo.delete(
            input_dto.notification_id,
            input_dto.user_id,
        )
        if result.is_err():
            return Err(result.unwrap_err())
        return Ok(None)
