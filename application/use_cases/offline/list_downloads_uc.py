"""List a user's active offline downloads (F4).

application/use_cases/offline/list_downloads_uc.py
───────────────────────────────────────────────────
Returns the active registry rows for a user (optionally scoped to one device),
enriched with the book's title / author / cover so clients can render their
offline library.  A book that no longer exists is skipped defensively.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.offline_repo import OfflineRepo
from domain.entities.offline_download import OfflineDownload
from shared.errors import AppError
from shared.ids import BookId, UserId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ListDownloadsInput:
    user_id: UserId
    device_id: str | None = None


@dataclass(frozen=True)
class OfflineBookItem:
    download: OfflineDownload
    title: str
    author: str
    cover_url: str | None
    file_size_mb: float


@dataclass(frozen=True)
class ListDownloadsOutput:
    items: list[OfflineBookItem]


class ListDownloadsUseCase:
    def __init__(self, offline_repo: OfflineRepo, book_repo: BookRepo) -> None:
        self._offline_repo = offline_repo
        self._book_repo = book_repo

    async def __call__(self, input_dto: ListDownloadsInput) -> Result[ListDownloadsOutput, AppError]:
        result = await self._offline_repo.list_active(input_dto.user_id, input_dto.device_id)
        if result.is_err():
            return Err(result.unwrap_err())

        items: list[OfflineBookItem] = []
        for download in result.unwrap():
            book_result = await self._book_repo.get_by_id(BookId(download.book_id))
            if book_result.is_err():
                logger.debug("[ListDownloads] Skipping book %s: %s", download.book_id, book_result.unwrap_err())
                continue
            book = book_result.unwrap()
            file_size_mb = (
                download.file_size_bytes / (1024 * 1024) if download.file_size_bytes > 0 else book.file_size_mb
            )
            items.append(
                OfflineBookItem(
                    download=download,
                    title=book.title,
                    author=book.author,
                    cover_url=book.cover_url,
                    file_size_mb=file_size_mb,
                )
            )

        return Ok(ListDownloadsOutput(items=items))
