from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.notification_repo import NotificationRepo
from domain.entities.notification import NotificationPreference
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class UpdatePreferenceInput:
    user_id: UserId
    type: str
    enabled: bool


@dataclass(frozen=True)
class PreferenceItem:
    type: str
    enabled: bool


class UpdateNotificationPreferenceUseCase:
    def __init__(self, notification_repo: NotificationRepo) -> None:
        self._notification_repo = notification_repo

    async def __call__(self, input_dto: UpdatePreferenceInput) -> Result[PreferenceItem, AppError]:
        pref = NotificationPreference(
            user_id=input_dto.user_id,
            type=input_dto.type,
            enabled=input_dto.enabled,
        )
        result = await self._notification_repo.update_preference(pref)
        if result.is_err():
            return Err(result.unwrap_err())
        return Ok(PreferenceItem(type=result.unwrap().type, enabled=result.unwrap().enabled))
