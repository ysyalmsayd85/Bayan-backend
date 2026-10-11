from __future__ import annotations

from dataclasses import dataclass

from shared.ids import UserId
from shared.time_utils import UtcDatetime, utc_now


@dataclass(frozen=True)
class PushSubscription:
    """A Web Push subscription registered by a reader's browser (F5)."""

    id: str
    user_id: UserId
    endpoint: str
    p256dh: str
    auth: str
    created_at: UtcDatetime = utc_now()
