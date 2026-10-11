from __future__ import annotations

from typing import Protocol, runtime_checkable

from domain.entities.notification import Notification, NotificationPreference
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Result


@runtime_checkable
class NotificationRepo(Protocol):
    async def list_by_user(
        self, user_id: UserId, limit: int = 50, offset: int = 0
    ) -> Result[list[Notification], AppError]: ...

    async def count_by_user(self, user_id: UserId) -> Result[int, AppError]: ...

    async def unread_count(self, user_id: UserId) -> Result[int, AppError]: ...

    async def get_by_id(self, notification_id: str) -> Result[Notification, AppError]: ...

    async def mark_read(self, notification_id: str, user_id: UserId) -> Result[None, AppError]: ...

    async def mark_all_read(self, user_id: UserId) -> Result[int, AppError]: ...

    async def delete(self, notification_id: str, user_id: UserId) -> Result[None, AppError]: ...

    async def create(self, notification: Notification) -> Result[Notification, AppError]: ...

    async def get_preferences(self, user_id: UserId) -> Result[list[NotificationPreference], AppError]: ...

    async def update_preference(
        self, preference: NotificationPreference
    ) -> Result[NotificationPreference, AppError]: ...
