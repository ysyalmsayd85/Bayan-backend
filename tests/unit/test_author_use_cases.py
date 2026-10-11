"""Unit tests for the F3 author use cases (list + detail)."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from application.use_cases.authors.get_author_uc import (
    GetAuthorInput,
    GetAuthorOutput,
    GetAuthorUseCase,
)
from application.use_cases.authors.list_authors_uc import (
    AuthorSummary,
    ListAuthorsInput,
    ListAuthorsOutput,
    ListAuthorsUseCase,
)
from domain.entities.author import Author
from domain.entities.book import Book
from shared.errors import AppError
from shared.ids import AuthorId, TenantId
from shared.pagination import Page, Paginated
from shared.result import Err, Ok

TENANT = TenantId("00000000000000000000000000000000")


def _author(aid: int, name: str, bio: str | None = None) -> Author:
    return Author(
        tenant_id=TENANT,
        id=AuthorId(aid),
        name=name,
        bio=bio,
        created_at=datetime(2024, 1, 1, tzinfo=UTC),
    )


def _book(bid: int, title: str, author_id: int | None = None) -> Book:
    return Book(
        tenant_id=TENANT,
        id=bid,
        title=title,
        author="someone",
        author_id=author_id,
        added_at=datetime(2024, 1, 1, tzinfo=UTC),
        views=10,
    )


def _with_count(author: Author, book_count: int) -> MagicMock:
    pairing = MagicMock()
    pairing.author = author
    pairing.book_count = book_count
    return pairing


@pytest.fixture
def author_repo() -> MagicMock:
    repo = MagicMock()
    repo.get_or_create = AsyncMock()
    repo.get_by_id = AsyncMock()
    repo.list_with_counts = AsyncMock()
    repo.count_books = AsyncMock()
    return repo


@pytest.fixture
def book_repo() -> MagicMock:
    repo = MagicMock()
    repo.get_books_by_author = AsyncMock()
    return repo


class TestListAuthorsUseCase:
    async def test_lists_authors_with_counts(self, author_repo: MagicMock) -> None:
        items = [
            _with_count(_author(1, "باولو كويلو"), 5),
            _with_count(_author(2, "نجيب محفوظ"), 3),
        ]
        author_repo.list_with_counts.return_value = Ok(Paginated(items=items, total=2, page=None))

        uc = ListAuthorsUseCase(author_repo=author_repo)
        result = await uc(ListAuthorsInput(search="", page=Page(limit=25)))
        assert result.is_ok()
        output: ListAuthorsOutput = result.unwrap()
        assert isinstance(output.items[0], AuthorSummary)
        assert output.items[0].name == "باولو كويلو"
        assert output.items[0].book_count == 5
        assert output.total == 2
        author_repo.list_with_counts.assert_awaited_once()

    async def test_empty_catalogue(self, author_repo: MagicMock) -> None:
        author_repo.list_with_counts.return_value = Ok(Paginated(items=[], total=0, page=None))

        uc = ListAuthorsUseCase(author_repo=author_repo)
        result = await uc(ListAuthorsInput())
        assert result.is_ok()
        assert result.unwrap().items == []

    async def test_propagates_repo_error(self, author_repo: MagicMock) -> None:
        author_repo.list_with_counts.return_value = Err(AppError.UNAVAILABLE)

        uc = ListAuthorsUseCase(author_repo=author_repo)
        result = await uc(ListAuthorsInput())
        assert result.is_err()
        assert result.unwrap_err() == AppError.UNAVAILABLE


class TestGetAuthorUseCase:
    async def test_returns_author_with_books(
        self,
        author_repo: MagicMock,
        book_repo: MagicMock,
    ) -> None:
        author_repo.get_by_id.return_value = Ok(_author(7, "جبران خليل جبران", bio="شاعر"))
        author_repo.count_books.return_value = Ok(2)
        book_repo.get_books_by_author.return_value = Ok(
            Paginated(items=[_book(11, "النبي", author_id=7)], total=1, page=None)
        )

        uc = GetAuthorUseCase(author_repo=author_repo, book_repo=book_repo)
        result = await uc(GetAuthorInput(author_id=AuthorId(7)))
        assert result.is_ok()
        output: GetAuthorOutput = result.unwrap()
        assert output.author_id == 7
        assert output.name == "جبران خليل جبران"
        assert output.bio == "شاعر"
        assert output.book_count == 2
        assert len(output.books) == 1
        assert output.books[0].title == "النبي"
        assert output.total_books == 1

    async def test_missing_author_maps_to_not_found(
        self,
        author_repo: MagicMock,
        book_repo: MagicMock,
    ) -> None:
        author_repo.get_by_id.return_value = Err(AppError.NOT_FOUND)

        uc = GetAuthorUseCase(author_repo=author_repo, book_repo=book_repo)
        result = await uc(GetAuthorInput(author_id=AuthorId(999)))
        assert result.is_err()
        assert result.unwrap_err() == AppError.NOT_FOUND
        book_repo.get_books_by_author.assert_not_awaited()

    async def test_books_are_optional(
        self,
        author_repo: MagicMock,
        book_repo: MagicMock,
    ) -> None:
        author_repo.get_by_id.return_value = Ok(_author(3, "طه حسين"))
        author_repo.count_books.return_value = Err(AppError.UNAVAILABLE)
        book_repo.get_books_by_author.return_value = Err(AppError.UNAVAILABLE)

        uc = GetAuthorUseCase(author_repo=author_repo, book_repo=book_repo)
        result = await uc(GetAuthorInput(author_id=AuthorId(3)))
        assert result.is_ok()
        output = result.unwrap()
        assert output.book_count == 0
        assert output.books == []
        assert output.total_books == 0
