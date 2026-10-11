from __future__ import annotations

from dataclasses import dataclass

from shared.ids import UserId
from shared.time_utils import UtcDatetime, utc_now


@dataclass(frozen=True)
class SavedBook:
    user_id: UserId
    book_id: int
    saved_at: UtcDatetime = utc_now()
