"""Register a book for offline reading and issue its signed download link (F4).

application/use_cases/offline/download_book_uc.py
──────────────────────────────────────────────────
The client asks to make a book available offline on a device.  The use case:

1. Resolves the book and refuses books with no ``file_url`` (API-not-downloadable).
2. Issues the standard entitled download token (reusing ``IssueDownloadTokenUseCase``)
   so the presentation layer can build the signed storage-proxy URL for the bytes.
3. Upserts the **(user, book, device)** registry row so the sync protocol can
   serve the package to that device.

The signed token itself is short-lived — a client that needs the bytes later
re-issues it via ``GET /books/{id}/download``; the registry row is the durable
record of the offline package.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.offline_repo import OfflineRepo
from application.use_cases.download.issue_download_token_use_case import (
    IssueDownloadTokenInput,
    IssueDownloadTokenUseCase,
)
from domain.entities.offline_download import DOWNLOAD_STATUS_ACTIVE, OfflineDownload
from shared.errors import AppError
from shared.ids import BookId, TenantId, UserId
from shared.result import Err, Ok, Result
from shared.time_utils import UtcDatetime, utc_now


@dataclass(frozen=True)
class DownloadBookInput:
    user_id: UserId
    book_id: int
    device_id: str
    tenant_id: TenantId | None = None


@dataclass(frozen=True)
class DownloadBookOutput:
    book_id: int
    title: str
    author: str
    cover_url: str | None
    book_hash: str
    file_size_mb: float
    status: str
    downloaded_at: UtcDatetime
    download_token: str
    expires_in: int


class DownloadBookUseCase:
    def __init__(
        self,
        book_repo: BookRepo,
        issue_download_token_uc: IssueDownloadTokenUseCase,
        offline_repo: OfflineRepo,
    ) -> None:
        self._book_repo = book_repo
        self._issue_download_token_uc = issue_download_token_uc
        self._offline_repo = offline_repo

    async def __call__(self, input_dto: DownloadBookInput) -> Result[DownloadBookOutput, AppError]:
        book_result = await self._book_repo.get_by_id(BookId(input_dto.book_id))
        if book_result.is_err():
            return Err(book_result.unwrap_err())
        book = book_result.unwrap()

        if not book.file_url:
            return Err(AppError.NOT_FOUND)

        issued_result = await self._issue_download_token_uc(
            IssueDownloadTokenInput(
                user_id=input_dto.user_id,
                book_id=input_dto.book_id,
                tenant_id=input_dto.tenant_id,
            )
        )
        if issued_result.is_err():
            return Err(issued_result.unwrap_err())
        issued = issued_result.unwrap()

        now = utc_now()
        download = OfflineDownload(
            id=0,
            user_id=input_dto.user_id,
            book_id=input_dto.book_id,
            device_id=input_dto.device_id,
            status=DOWNLOAD_STATUS_ACTIVE,
            file_url=book.file_url,
            book_hash=book.book_hash,
            file_size_bytes=int(book.file_size_mb * 1024 * 1024),
            downloaded_at=now,
            updated_at=now,
        )
        saved_result = await self._offline_repo.save(download)
        if saved_result.is_err():
            return Err(saved_result.unwrap_err())
        saved = saved_result.unwrap()

        return Ok(
            DownloadBookOutput(
                book_id=int(book.id),
                title=book.title,
                author=book.author,
                cover_url=book.cover_url,
                book_hash=book.book_hash,
                file_size_mb=book.file_size_mb,
                status=saved.status,
                downloaded_at=saved.downloaded_at,
                download_token=issued.download_token,
                expires_in=max(0, issued.expires_at - int(time.time())),
            )
        )
