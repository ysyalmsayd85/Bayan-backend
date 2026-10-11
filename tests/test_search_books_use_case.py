"""Tests for the search books use case."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest

from application.dto.search_dto import SearchQueryDTO
from application.use_cases.search_books_use_case import (
    SearchBooksInput,
    SearchBooksUseCase,
)
from domain.entities.book import Book
from shared.errors import AppError
from shared.ids import BookId
from shared.pagination import Page, Paginated
from shared.result import Err, Ok
from tests.conftest import DEFAULT_TEST_TENANT

pytestmark = pytest.mark.asyncio


def _make_book(book_id: int, title: str = "كتاب") -> Book:
    """Create a book fixture with the given id and title."""
    return Book(
        tenant_id=DEFAULT_TEST_TENANT,
        id=BookId(book_id),
        title=title,
        author="مؤلف",
        description="وصف",
        added_at=datetime.now(UTC),
        views=10,
        downloads=5,
    )


class TestSearchBooksUseCase:
    """Tests for SearchBooksUseCase."""

    @pytest.fixture
    def use_case(self) -> SearchBooksUseCase:
        """Set up a SearchBooksUseCase with mocked repo and cache."""
        book_repo = AsyncMock()
        cache = AsyncMock()
        quota_port = AsyncMock()
        tenant_repo = AsyncMock()
        return SearchBooksUseCase(
            book_repo=book_repo,
            cache=cache,
            quota_port=quota_port,
            tenant_repo=tenant_repo,
        )

    async def test_empty_query_returns_invalid_input(self, use_case: SearchBooksUseCase) -> None:
        """Return invalid input error for an empty query."""
        result = await use_case(SearchBooksInput(query=""))
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.INVALID_INPUT

    async def test_sanitized_empty_query_returns_invalid(self, use_case: SearchBooksUseCase) -> None:
        """Return invalid input error for a whitespace-only query."""
        result = await use_case(SearchBooksInput(query="   "))
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.INVALID_INPUT

    async def test_repo_error_propagates(self, use_case: SearchBooksUseCase) -> None:
        """Propagate an error from the repository."""
        use_case._repo.search = AsyncMock(return_value=Err(AppError.INTERNAL))  # type: ignore[method-assign]
        result = await use_case(SearchBooksInput(query="الخيميائي", user_id=1))
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.INTERNAL

    async def test_empty_results_returns_ok_with_empty_list(self, use_case: SearchBooksUseCase) -> None:
        """Return an OK result with an empty books list for no results."""
        use_case._repo.search = AsyncMock(  # type: ignore[method-assign]
            return_value=Ok(Paginated(items=[], total=0, page=Page(limit=20, offset=0)))
        )
        result = await use_case(SearchBooksInput(query="الخيميائي"))
        assert isinstance(result, Ok)
        output = result.unwrap()
        assert output.books == []
        assert output.from_scraper is False

    async def test_returns_ranked_results(self, use_case: SearchBooksUseCase) -> None:
        """Return ranked search results."""
        books = [
            _make_book(1, title="الخيميائي"),
            _make_book(2, title="كتاب آخر"),
        ]
        use_case._repo.search = AsyncMock(  # type: ignore[method-assign]
            return_value=Ok(Paginated(items=books, total=2, page=Page(limit=20, offset=0)))
        )
        result = await use_case(SearchBooksInput(query="الخيميائي", max_results=2))
        assert isinstance(result, Ok)
        output = result.unwrap()
        assert len(output.books) == 2

    async def test_respects_max_results(self, use_case: SearchBooksUseCase) -> None:
        """Limit results to the requested maximum."""
        books = [_make_book(i, title=f"عنوان {i}") for i in range(10)]
        use_case._repo.search = AsyncMock(  # type: ignore[method-assign]
            return_value=Ok(Paginated(items=books, total=10, page=Page(limit=20, offset=0)))
        )
        result = await use_case(SearchBooksInput(query="عنوان", max_results=3))
        assert isinstance(result, Ok)
        assert len(result.unwrap().books) == 3

    async def test_query_string(self, use_case: SearchBooksUseCase) -> None:
        """Pass the query string through to the repository."""
        use_case._repo.search = AsyncMock(return_value=Err(AppError.INTERNAL))  # type: ignore[method-assign]
        await use_case(SearchBooksInput(query="الخيميائي"))
        call_args = use_case._repo.search.call_args[0][0]
        assert isinstance(call_args, SearchQueryDTO)

    async def test_requests_candidate_window_not_requested_page(self, use_case: SearchBooksUseCase) -> None:
        """P2-2: fetch a candidate window (page 1, up to _MAX_CANDIDATES) so
        ranking happens across the candidate set BEFORE page slicing.  The old
        code passed the requested page/page_size to the repo, which sliced in
        SQL before ranking."""
        use_case._repo.search = AsyncMock(  # type: ignore[method-assign]
            return_value=Ok(Paginated(items=[], total=0, page=Page(limit=20, offset=0)))
        )
        await use_case(SearchBooksInput(query="عنوان", page=3, max_results=5))
        from application.use_cases import search_books_use_case

        q = use_case._repo.search.call_args[0][0]
        assert q.pagination.page == 1
        assert q.pagination.page_size >= search_books_use_case._MAX_CANDIDATES
        assert q.pagination.page_size >= 5

    async def test_ranking_before_slice(self, use_case: SearchBooksUseCase) -> None:
        """P2-2: a book with an exact title match is ranked first and thus
        included in the first page even when it is not the first row returned
        by the repository."""
        books = [
            _make_book(1, title="كلمة"),
            _make_book(2, title="كلمة"),
            _make_book(3, title="كلمة"),
            _make_book(4, title="كلمة"),
            _make_book(5, title="الكيميائي السري"),
            _make_book(6, title="كلمة"),
        ]
        use_case._repo.search = AsyncMock(  # type: ignore[method-assign]
            return_value=Ok(Paginated(items=books, total=6, page=Page(limit=20, offset=0)))
        )
        result = await use_case(SearchBooksInput(query="الكيميائي السري", max_results=5, page=1))
        assert isinstance(result, Ok)
        out = result.unwrap()
        # The exact-title match ranks first and is included in page 1.
        assert out.books[0].id == BookId(5)
        assert len(out.books) == 5
        # A second page is the NEXT slice of the SAME ranked list (exactly one
        # book, since page 1 consumed 5 of the 6 candidates).
        second = await use_case(SearchBooksInput(query="الكيميائي السري", max_results=5, page=2))
        assert isinstance(second, Ok)
        second_books = second.unwrap().books
        assert len(second_books) == 1
        # The remaining candidate is not the already-returned exact match.
        assert second_books[0].id != BookId(5)

    async def test_cache_key_includes_filters(self, use_case: SearchBooksUseCase) -> None:
        """P2-1: the cache key must distinguish different filters, not just the
        query text, so a filtered/page variant is not served a lookalike."""
        use_case._repo.search = AsyncMock(  # type: ignore[method-assign]
            return_value=Ok(Paginated(items=[_make_book(1)], total=1, page=Page(limit=20, offset=0)))
        )
        use_case._cache.get = AsyncMock(return_value=Ok(None))  # force cache miss
        await use_case(SearchBooksInput(query="عنوان", category_id="12", page=2, sort="newest"))
        key = use_case._cache.get.call_args[0][0]
        assert "|cat=12" in key
        assert "|sort=newest" in key

        # A plain query uses a different key.
        use_case._cache.get = AsyncMock(return_value=Ok(None))
        await use_case(SearchBooksInput(query="عنوان"))
        plain_key = use_case._cache.get.call_args[0][0]
        assert plain_key != key

    async def test_cache_hit_serves_page_slice(self, use_case: SearchBooksUseCase) -> None:
        """P2-1/P2-2: a cache hit returns the correct page slice of the cached
        ranked list rather than always the head of the list."""
        import json

        from application.use_cases.search_books_use_case import _book_to_dict

        books = [_make_book(i, title=f"عنوان {i}") for i in range(1, 8)]
        payload = json.dumps(
            {"books": [_book_to_dict(b) for b in books], "from_scraper": False},
            ensure_ascii=False,
        )
        use_case._cache.get = AsyncMock(return_value=Ok(payload))  # type: ignore[method-assign]
        result = await use_case(SearchBooksInput(query="عنوان", max_results=3, page=2))
        assert isinstance(result, Ok)
        books_out = result.unwrap().books
        assert len(books_out) == 3
        assert books_out[0].id == BookId(4)

    async def test_page_beyond_candidates_returns_empty(self, use_case: SearchBooksUseCase) -> None:
        """A requested page beyond the available ranked candidates is empty,
        not the tail of the list."""
        books = [_make_book(i, title="عنوان") for i in range(4)]
        use_case._repo.search = AsyncMock(  # type: ignore[method-assign]
            return_value=Ok(Paginated(items=books, total=4, page=Page(limit=20, offset=0)))
        )
        result = await use_case(SearchBooksInput(query="عنوان", max_results=5, page=2))
        assert isinstance(result, Ok)
        assert result.unwrap().books == []
