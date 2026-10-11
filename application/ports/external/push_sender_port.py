from __future__ import annotations

from typing import Protocol, runtime_checkable

from shared.errors import AppError
from shared.ids import UserId
from shared.result import Result


@runtime_checkable
class PushSender(Protocol):
    """External Web Push transport that delivers encrypted messages (F5)."""

    async def send(
        self,
        user_id: UserId,
        title: str,
        body: str,
        payload: dict | None = None,
        url: str | None = None,
    ) -> Result[int, AppError]:
        """Send a push notification to every subscription of *user_id*.

        Returns the number of successful deliveries.  Stale subscriptions
        (410/404 from the push service) are pruned by the implementation.
        """
