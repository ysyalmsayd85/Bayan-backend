from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.notification_repo import NotificationRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class ListNotificationsInput:
    user_id: UserId
    limit: int = 50
    offset: int = 0


@dataclass(frozen=True)
class NotificationItem:
    id: str
    type: str
    title: str
    body: str = ""
    is_read: bool = False
    payload: dict | None = None
    created_at: str = ""


@dataclass(frozen=True)
class ListNotificationsOutput:
    notifications: list[NotificationItem]
    total: int
    unread: int


class ListNotificationsUseCase:
    def __init__(self, notification_repo: NotificationRepo) -> None:
        self._notification_repo = notification_repo

    async def __call__(self, input_dto: ListNotificationsInput) -> Result[ListNotificationsOutput, AppError]:
        notifications_result = await self._notification_repo.list_by_user(
            input_dto.user_id,
            limit=input_dto.limit,
            offset=input_dto.offset,
        )
        if notifications_result.is_err():
            return Err(notifications_result.unwrap_err())

        total_result = await self._notification_repo.count_by_user(input_dto.user_id)
        if total_result.is_err():
            return Err(total_result.unwrap_err())

        unread_result = await self._notification_repo.unread_count(input_dto.user_id)
        if unread_result.is_err():
            return Err(unread_result.unwrap_err())

        return Ok(
            ListNotificationsOutput(
                notifications=[
                    NotificationItem(
                        id=n.id,
                        type=n.type,
                        title=n.title,
                        body=n.body,
                        is_read=n.is_read,
                        payload=n.payload,
                        created_at=n.created_at.isoformat(),
                    )
                    for n in notifications_result.unwrap()
                ],
                total=total_result.unwrap(),
                unread=unread_result.unwrap(),
            )
        )
