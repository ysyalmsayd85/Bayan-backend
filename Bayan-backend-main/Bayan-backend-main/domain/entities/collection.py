from __future__ import annotations

from dataclasses import dataclass

from shared.ids import UserId
from shared.time_utils import UtcDatetime, utc_now


@dataclass(frozen=True)
class Collection:
    id: str
    user_id: UserId
    name: str
    description: str = ""
    book_count: int = 0
    created_at: UtcDatetime = utc_now()
