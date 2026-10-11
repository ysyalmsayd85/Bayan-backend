from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.notification_repo import NotificationRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class MarkAllNotificationsReadInput:
    user_id: UserId


@dataclass(frozen=True)
class MarkAllNotificationsReadOutput:
    updated: int


class MarkAllNotificationsReadUseCase:
    def __init__(self, notification_repo: NotificationRepo) -> None:
        self._notification_repo = notification_repo

    async def __call__(
        self, input_dto: MarkAllNotificationsReadInput
    ) -> Result[MarkAllNotificationsReadOutput, AppError]:
        result = await self._notification_repo.mark_all_read(input_dto.user_id)
        if result.is_err():
            return Err(result.unwrap_err())
        return Ok(MarkAllNotificationsReadOutput(updated=result.unwrap()))
