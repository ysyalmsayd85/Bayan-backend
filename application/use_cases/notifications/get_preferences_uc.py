from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.notification_repo import NotificationRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class GetNotificationPreferencesInput:
    user_id: UserId


@dataclass(frozen=True)
class PreferenceItem:
    type: str
    enabled: bool


@dataclass(frozen=True)
class GetNotificationPreferencesOutput:
    preferences: list[PreferenceItem]


class GetNotificationPreferencesUseCase:
    def __init__(self, notification_repo: NotificationRepo) -> None:
        self._notification_repo = notification_repo

    async def __call__(
        self, input_dto: GetNotificationPreferencesInput
    ) -> Result[GetNotificationPreferencesOutput, AppError]:
        result = await self._notification_repo.get_preferences(input_dto.user_id)
        if result.is_err():
            return Err(result.unwrap_err())
        return Ok(
            GetNotificationPreferencesOutput(
                preferences=[PreferenceItem(type=p.type, enabled=p.enabled) for p in result.unwrap()],
            )
        )
