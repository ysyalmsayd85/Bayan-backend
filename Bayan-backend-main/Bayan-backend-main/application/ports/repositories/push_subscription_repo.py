from __future__ import annotations

from typing import Protocol, runtime_checkable

from domain.entities.push_subscription import PushSubscription
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Result


@runtime_checkable
class PushSubscriptionRepo(Protocol):
    """Persistent storage for Web Push subscriptions (F5)."""

    async def add(self, subscription: PushSubscription) -> Result[PushSubscription, AppError]: ...

    async def remove(self, user_id: UserId, endpoint: str) -> Result[None, AppError]: ...

    async def remove_by_endpoint(self, endpoint: str) -> Result[None, AppError]: ...

    async def list_for_user(self, user_id: UserId) -> Result[list[PushSubscription], AppError]: ...
