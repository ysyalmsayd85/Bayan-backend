from __future__ import annotations

from dataclasses import dataclass

from shared.ids import UserId
from shared.time_utils import UtcDatetime, utc_now


@dataclass(frozen=True)
class Notification:
    id: str
    user_id: UserId
    type: str
    title: str
    body: str = ""
    is_read: bool = False
    payload: dict | None = None
    created_at: UtcDatetime = utc_now()


@dataclass(frozen=True)
class NotificationPreference:
    user_id: UserId
    type: str
    enabled: bool = True
