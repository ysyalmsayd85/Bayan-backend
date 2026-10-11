from __future__ import annotations

from dataclasses import dataclass

from shared.ids import UserId
from shared.time_utils import UtcDatetime, utc_now


@dataclass(frozen=True)
class NoteAnchor:
    paragraph_index: int
    start_offset: int
    end_offset: int


@dataclass(frozen=True)
class ReaderNote:
    id: str
    user_id: UserId
    book_id: int
    page: int
    quote: str = ""
    note: str = ""
    color: str = "yellow"
    created_at: UtcDatetime = utc_now()
    anchor: NoteAnchor | None = None
