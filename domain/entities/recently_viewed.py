from __future__ import annotations

from dataclasses import dataclass

from shared.ids import UserId
from shared.time_utils import UtcDatetime, utc_now


@dataclass(frozen=True)
class RecentlyViewed:
    user_id: UserId
    book_id: int
    viewed_at: UtcDatetime = utc_now()
