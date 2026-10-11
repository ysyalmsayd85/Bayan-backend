"""Unit tests for IssueDownloadTokenUseCase (P1-3)."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest

from application.ports.repositories.book_repo import BookRepo
from application.services.download_token_service import DownloadTokenService
from application.use_cases.download.issue_download_token_use_case import (
    IssueDownloadTokenInput,
    IssueDownloadTokenUseCase,
)
from domain.entities.book import Book
from shared.errors import AppError
from shared.ids import BookId, TenantId, mk_user_id
from shared.result import Err, Ok

TEST_TENANT = TenantId("tenant-1")


def _book(book_id: int = 1, file_url: str | None = "https://files.bayan.app/books/x.pdf") -> Book:
    return Book(
        tenant_id=TEST_TENANT,
        id=BookId(book_id),
        title="كتاب",
        author="مؤلف",
        category_id=1,
        added_at=datetime.now(UTC),
        file_url=file_url,
        file_size_mb=2.0,
        views=1,
        downloads=0,
    )


@pytest.fixture
def book_repo() -> AsyncMock:
    return AsyncMock(spec=BookRepo)


@pytest.fixture
def token_service() -> DownloadTokenService:
    return DownloadTokenService("k" * 32, ttl_seconds=60)


@pytest.fixture
def uc(
    book_repo: AsyncMock,
    token_service: DownloadTokenService,
) -> IssueDownloadTokenUseCase:
    return IssueDownloadTokenUseCase(
        book_repo=book_repo,
        token_service=token_service,
    )


class TestIssueDownloadTokenUseCase:
    async def test_ok_issues_signed_token(
        self,
        uc: IssueDownloadTokenUseCase,
        book_repo: AsyncMock,
    ) -> None:
        book_repo.get_by_id = AsyncMock(return_value=Ok(_book()))

        result = await uc(IssueDownloadTokenInput(user_id=mk_user_id(), book_id=1))

        assert result.is_ok()
        out = result.unwrap()
        assert out.book_id == 1
        assert out.title == "كتاب"
        assert out.file_size_mb == 2.0
        assert out.download_token
        # issued token is valid for the book
        verified = await token_service_for(uc).verify(out.download_token)
        assert verified.token is not None
        assert verified.token.book_id == BookId(1)

    async def test_no_file_url(self, uc: IssueDownloadTokenUseCase, book_repo: AsyncMock) -> None:
        book_repo.get_by_id = AsyncMock(return_value=Ok(_book(file_url=None)))
        result = await uc(IssueDownloadTokenInput(user_id=mk_user_id(), book_id=1))
        assert result.is_err()
        assert result.unwrap_err() == AppError.NOT_FOUND

    async def test_book_not_found(self, uc: IssueDownloadTokenUseCase, book_repo: AsyncMock) -> None:
        book_repo.get_by_id = AsyncMock(return_value=Err(AppError.NOT_FOUND))
        result = await uc(IssueDownloadTokenInput(user_id=mk_user_id(), book_id=999))
        assert result.is_err()


def token_service_for(uc: IssueDownloadTokenUseCase) -> DownloadTokenService:
    return uc._token_service  # type: ignore[attr-defined]
