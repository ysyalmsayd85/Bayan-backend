"""Unit tests for the F4 offline download use cases."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest

from application.use_cases.offline.download_book_uc import DownloadBookInput, DownloadBookUseCase
from application.use_cases.offline.list_downloads_uc import ListDownloadsInput, ListDownloadsUseCase
from application.use_cases.offline.remove_download_uc import RemoveDownloadInput, RemoveDownloadUseCase
from application.use_cases.offline.toggle_open_uc import MarkOpenedInput, MarkOpenedUseCase
from domain.entities.book import Book
from domain.entities.offline_download import DOWNLOAD_STATUS_ACTIVE, OfflineDownload
from shared.errors import AppError
from shared.ids import BookId, UserId
from shared.result import Err, Ok
from tests.conftest import DEFAULT_TEST_TENANT

_USER = UserId("user-1")
_DEVICE = "device-phone-1"
_NOW = datetime(2026, 9, 1, 12, 0, 0, tzinfo=UTC)


def _book(book_id: int, *, file_url: str | None = "https://r2.example/b.pdf") -> Book:
    return Book(
        tenant_id=DEFAULT_TEST_TENANT,
        id=BookId(book_id),
        title=f"كتاب {book_id}",
        author="مؤلف",
        file_url=file_url,
        cover_url="https://r2.example/cover.jpg",
        book_hash=f"hash-{book_id}",
        file_size_mb=1.5,
    )


def _download(*, book_id: int, status: str = DOWNLOAD_STATUS_ACTIVE, opened: bool = False) -> OfflineDownload:
    return OfflineDownload(
        id=10 + book_id,
        user_id=_USER,
        book_id=book_id,
        device_id=_DEVICE,
        status=status,
        file_url="https://r2.example/b.pdf",
        book_hash=f"hash-{book_id}",
        file_size_bytes=1572864,
        downloaded_at=_NOW,
        last_opened_at=_NOW if opened else None,
        updated_at=_NOW,
    )


class TestDownloadBookUseCase:
    def setup_method(self) -> None:
        self.book_repo = AsyncMock()
        self.issue_uc = AsyncMock()
        self.offline_repo = AsyncMock()
        self.uc = DownloadBookUseCase(
            book_repo=self.book_repo,  # type: ignore[arg-type]
            issue_download_token_uc=self.issue_uc,  # type: ignore[arg-type]
            offline_repo=self.offline_repo,  # type: ignore[arg-type]
        )

    async def test_happy_path(self) -> None:
        self.book_repo.get_by_id.return_value = Ok(_book(1))
        self.issue_uc.return_value = Ok(
            type(
                "IssueOutput",
                (),
                {
                    "book_id": 1,
                    "title": "كتاب 1",
                    "download_token": "tok",
                    "expires_at": 1900000000,
                    "file_size_mb": 1.5,
                },
            )()
        )
        self.offline_repo.save.return_value = Ok(_download(book_id=1))

        result = await self.uc(DownloadBookInput(user_id=_USER, book_id=1, device_id=_DEVICE))

        assert result.is_ok()
        out = result.unwrap()
        assert out.book_id == 1
        assert out.status == DOWNLOAD_STATUS_ACTIVE
        assert out.download_token == "tok"
        assert out.file_size_mb == 1.5
        self.offline_repo.save.assert_awaited_once()

    async def test_book_without_file_rejected(self) -> None:
        self.book_repo.get_by_id.return_value = Ok(_book(2, file_url=None))

        result = await self.uc(DownloadBookInput(user_id=_USER, book_id=2, device_id=_DEVICE))

        assert result.is_err()
        assert result.unwrap_err() == AppError.NOT_FOUND

    async def test_missing_book_propagates(self) -> None:
        self.book_repo.get_by_id.return_value = Err(AppError.NOT_FOUND)

        result = await self.uc(DownloadBookInput(user_id=_USER, book_id=999, device_id=_DEVICE))

        assert result.is_err()
        assert result.unwrap_err() == AppError.NOT_FOUND


class TestListDownloadsUseCase:
    def setup_method(self) -> None:
        self.offline_repo = AsyncMock()
        self.book_repo = AsyncMock()
        self.uc = ListDownloadsUseCase(
            offline_repo=self.offline_repo,  # type: ignore[arg-type]
            book_repo=self.book_repo,  # type: ignore[arg-type]
        )

    async def test_lists_active_with_book_details(self) -> None:
        self.offline_repo.list_active.return_value = Ok([_download(book_id=1), _download(book_id=2)])
        self.book_repo.get_by_id.side_effect = [Ok(_book(1)), Ok(_book(2))]

        result = await self.uc(ListDownloadsInput(user_id=_USER))

        assert result.is_ok()
        items = result.unwrap().items
        assert len(items) == 2
        assert items[0].title == "كتاب 1"
        assert items[0].cover_url == "https://r2.example/cover.jpg"

    async def test_skips_missing_books(self) -> None:
        self.offline_repo.list_active.return_value = Ok([_download(book_id=1)])
        self.book_repo.get_by_id.return_value = Err(AppError.NOT_FOUND)

        result = await self.uc(ListDownloadsInput(user_id=_USER))

        assert result.is_ok()
        assert result.unwrap().items == []


class TestRemoveDownloadUseCase:
    async def test_delegates(self) -> None:
        offline_repo = AsyncMock()
        offline_repo.remove.return_value = Ok(None)
        uc = RemoveDownloadUseCase(offline_repo=offline_repo)  # type: ignore[arg-type]

        result = await uc(RemoveDownloadInput(user_id=_USER, book_id=1, device_id=_DEVICE))

        assert result.is_ok()
        offline_repo.remove.assert_awaited_once_with(_USER, 1, _DEVICE)


class TestMarkOpenedUseCase:
    async def test_delegates(self) -> None:
        offline_repo = AsyncMock()
        offline_repo.touch_opened.return_value = Err(AppError.NOT_FOUND)
        uc = MarkOpenedUseCase(offline_repo=offline_repo)  # type: ignore[arg-type]

        result = await uc(MarkOpenedInput(user_id=_USER, book_id=1, device_id=_DEVICE))

        assert result.is_err()
        assert result.unwrap_err() == AppError.NOT_FOUND
