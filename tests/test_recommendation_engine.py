"""Unit tests for the hybrid recommendation engine (F5).

tests/test_recommendation_engine.py
────────────────────────────────────
"""

from __future__ import annotations

from unittest.mock import AsyncMock

from domain.entities.book import Book
from domain.entities.reading_progress import ReadingProgress
from domain.entities.saved_book import SavedBook
from infrastructure.adapters.book_recommendation_engine import BookRecommendationEngine
from shared.errors import AppError
from shared.ids import BookId, TenantId, UserId
from shared.result import Err, Ok

TENANT = TenantId("test-tenant")
USER = UserId(42)


def _book(bid: int, title: str, category_id: int | None = None, views: int = 0) -> Book:
    return Book(
        tenant_id=TENANT,
        id=BookId(bid),
        title=title,
        author="Author",
        category_id=category_id,
        views=views,
    )


class _RepoMocks:
    def __init__(self) -> None:
        self.book_repo = AsyncMock()
        self.library_repo = AsyncMock()
        self.reader_repo = AsyncMock()

    def engine(self) -> BookRecommendationEngine:
        return BookRecommendationEngine(
            book_repo=self.book_repo,
            library_repo=self.library_repo,
            reader_repo=self.reader_repo,
        )


async def test_new_user_falls_back_to_trending() -> None:
    mocks = _RepoMocks()
    trending = [_book(1, "شعبية"), _book(2, "رائجة")]
    mocks.book_repo.get_trending_books = AsyncMock(return_value=Ok(trending))
    mocks.library_repo.get_saved_books = AsyncMock(return_value=Ok([]))
    mocks.reader_repo.list_reading_progress_since = AsyncMock(return_value=Ok([]))
    mocks.book_repo.get_books_by_category = AsyncMock(return_value=Ok([]))
    mocks.book_repo.get_new_arrivals = AsyncMock(return_value=Ok([]))

    result = await mocks.engine().get_recommendations(USER, limit=10)

    assert result.is_ok()
    assert sorted(b.id for b in result.unwrap()) == [1, 2]


async def test_category_affinity_ranks_above_trending() -> None:
    mocks = _RepoMocks()
    saved = SavedBook(user_id=USER, book_id=1)
    progress = ReadingProgress(id="p1", user_id=USER, book_id=1, page=10)

    mocks.library_repo.get_saved_books = AsyncMock(return_value=Ok([saved]))
    mocks.reader_repo.list_reading_progress_since = AsyncMock(return_value=Ok([progress]))
    mocks.book_repo.get_by_ids = AsyncMock(return_value=Ok({"1": _book(1, "قد قرأتها", category_id=7)}))
    mocks.book_repo.get_trending_books = AsyncMock(return_value=Ok([_book(10, "ترند", category_id=99)]))
    mocks.book_repo.get_books_by_category = AsyncMock(return_value=Ok([_book(20, "في نفس الفئة", category_id=7)]))
    mocks.book_repo.get_new_arrivals = AsyncMock(return_value=Ok([]))

    result = await mocks.engine().get_recommendations(USER, limit=10)

    assert result.is_ok()
    books = result.unwrap()
    assert books[0].id == 20
    assert books[1].id == 10


async def test_already_interacted_books_are_excluded() -> None:
    mocks = _RepoMocks()
    saved = SavedBook(user_id=USER, book_id=1)
    mocks.library_repo.get_saved_books = AsyncMock(return_value=Ok([saved]))
    mocks.reader_repo.list_reading_progress_since = AsyncMock(return_value=Ok([]))
    mocks.book_repo.get_by_ids = AsyncMock(return_value=Ok({"1": _book(1, "خارج النطاق", category_id=7)}))
    mocks.book_repo.get_trending_books = AsyncMock(return_value=Ok([_book(1, "خارج النطاق"), _book(2, "مرشح ناجح")]))
    mocks.book_repo.get_books_by_category = AsyncMock(return_value=Ok([]))
    mocks.book_repo.get_new_arrivals = AsyncMock(return_value=Ok([]))

    result = await mocks.engine().get_recommendations(USER, limit=10)

    assert result.is_ok()
    assert [b.id for b in result.unwrap()] == [2]


async def test_signal_failures_do_not_break_recommendations() -> None:
    mocks = _RepoMocks()
    mocks.library_repo.get_saved_books = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
    mocks.reader_repo.list_reading_progress_since = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
    mocks.book_repo.get_trending_books = AsyncMock(return_value=Ok([_book(9, "ترند وحيد")]))
    mocks.book_repo.get_books_by_category = AsyncMock(return_value=Err(AppError.INTERNAL))
    mocks.book_repo.get_new_arrivals = AsyncMock(return_value=Ok([]))

    result = await mocks.engine().get_recommendations(USER, limit=10)

    assert result.is_ok()
    assert [b.id for b in result.unwrap()] == [9]


async def test_anonymous_user_gets_trending_only() -> None:
    mocks = _RepoMocks()
    mocks.book_repo.get_trending_books = AsyncMock(return_value=Ok([_book(3, "رائج")]))
    mocks.book_repo.get_books_by_category = AsyncMock(return_value=Ok([]))
    mocks.book_repo.get_new_arrivals = AsyncMock(return_value=Ok([]))

    result = await mocks.engine().get_recommendations(None, limit=5)

    assert result.is_ok()
    assert [b.id for b in result.unwrap()] == [3]


async def test_limit_respected() -> None:
    mocks = _RepoMocks()
    trending = [_book(i, f"كتاب {i}") for i in range(1, 7)]
    mocks.book_repo.get_trending_books = AsyncMock(return_value=Ok(trending))
    mocks.library_repo.get_saved_books = AsyncMock(return_value=Ok([]))
    mocks.reader_repo.list_reading_progress_since = AsyncMock(return_value=Ok([]))
    mocks.book_repo.get_books_by_category = AsyncMock(return_value=Ok([]))
    mocks.book_repo.get_new_arrivals = AsyncMock(return_value=Ok([]))

    result = await mocks.engine().get_recommendations(USER, limit=3)

    assert result.is_ok()
    assert len(result.unwrap()) == 3
