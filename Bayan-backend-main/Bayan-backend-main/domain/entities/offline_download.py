"""Offline reading download entity (F4).

domain/entities/offline_download.py
────────────────────────────────────
A single row in the per-user offline download registry (``user_downloads``).
One (user, book, device) triple owns one row; re-downloading the same book on
the same device upserts in place.
"""

from __future__ import annotations

from dataclasses import dataclass

from shared.ids import UserId
from shared.time_utils import UtcDatetime, utc_now

DOWNLOAD_STATUS_ACTIVE = "active"
DOWNLOAD_STATUS_REMOVED = "removed"

VALID_DOWNLOAD_STATUSES = frozenset({DOWNLOAD_STATUS_ACTIVE, DOWNLOAD_STATUS_REMOVED})


@dataclass(frozen=True)
class OfflineDownload:
    id: int
    user_id: UserId
    book_id: int
    device_id: str
    status: str = DOWNLOAD_STATUS_ACTIVE
    file_url: str = ""
    book_hash: str = ""
    file_size_bytes: int = 0
    downloaded_at: UtcDatetime = utc_now()
    last_opened_at: UtcDatetime | None = None
    updated_at: UtcDatetime = utc_now()

    @property
    def is_active(self) -> bool:
        return self.status == DOWNLOAD_STATUS_ACTIVE
