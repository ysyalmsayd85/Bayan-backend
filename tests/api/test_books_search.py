"""Tests for GET /books/search endpoint."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.dto.search_dto import SearchQueryDTO
from application.ports.external.cache_port import CachePort
from application.ports.repositories.book_repo import BookRepo
from domain.entities.book import Book
from presentation.api.dependencies import get_book_repo, get_cache_port, get_jwt_port
from presentation.api.routers.books_router import router
from shared.errors import AppError, TokenInvalidError
from shared.ids import BookId
from shared.pagination import Page, Paginated
from shared.result import Err, Ok
from tests.conftest import DEFAULT_TEST_TENANT


def _make_book(book_id: int, title: str = "كتاب", category_id: int = 1) -> Book:
    return Book(
        tenant_id=DEFAULT_TEST_TENANT,
        id=BookId(book_id),
        title=title,
        author="مؤلف",
        description="وصف",
        category_id=category_id,
        tags="اختبار",
        added_at=datetime.now(UTC),
        views=10,
        downloads=5,
        file_url="https://example.com/book.pdf",
        file_size_mb=1.5,
    )


def _anonymous_jwt_port() -> AsyncMock:
    """A JwtPort that never resolves a user, standing in for a headerless call."""
    port = AsyncMock()
    port.verify_access_token = AsyncMock(side_effect=TokenInvalidError("no token"))
    return port


@pytest.fixture
def mock_book_repo() -> AsyncMock:
    return AsyncMock(spec=BookRepo)


@pytest.fixture
def app(mock_book_repo: AsyncMock) -> FastAPI:
    app = FastAPI()
    app.include_router(router)

    def _override() -> AsyncMock:
        return mock_book_repo

    app.dependency_overrides[get_book_repo] = _override

    mock_cache = AsyncMock(spec=CachePort)
    mock_cache.get = AsyncMock(return_value=None)
    mock_cache.set = AsyncMock()
    app.dependency_overrides[get_cache_port] = lambda: mock_cache

    # /books/search now runs get_optional_user so an authenticated caller's JWT
    # tenant reaches the tenant scope (F-1). The route already required the DI
    # container via get_book_repo, so the port is stubbed the same way. These
    # tests send no Authorization header, so the real dependency would return
    # None without ever calling the port; the stub mirrors that anonymous
    # outcome.
    app.dependency_overrides[get_jwt_port] = lambda: _anonymous_jwt_port()

    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


class TestSearchBooksEndpoint:
    """Tests for GET /books/search."""

    def test_search_with_query(self, client: TestClient, mock_book_repo: AsyncMock) -> None:
        """Text search returns paginated results."""
        books = [_make_book(1, title="الخيميائي")]
        paginated = Paginated(items=books, total=1, page=Page(limit=20, offset=0))
        mock_book_repo.search = AsyncMock(return_value=Ok(paginated))

        resp = client.get("/books/search?q=الخيميائي")

        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 1
        assert len(data["results"]) == 1
        assert data["results"][0]["title"] == "الخيميائي"
        assert data["page"] == 1
        assert data["page_size"] == 20
        assert data["has_next"] is False
        assert data["from_scraper"] is False

    def test_browse_by_category(self, client: TestClient, mock_book_repo: AsyncMock) -> None:
        """Browse by category_id without q returns results."""
        books = [_make_book(1, category_id=5)]
        paginated = Paginated(items=books, total=1, page=Page(limit=20, offset=0))
        mock_book_repo.search = AsyncMock(return_value=Ok(paginated))

        resp = client.get("/books/search?category_id=5")

        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 1
        assert len(data["results"]) == 1

    def test_both_empty_returns_422(self, client: TestClient, mock_book_repo: AsyncMock) -> None:
        """Both q and category_id empty returns 422."""
        resp = client.get("/books/search")

        assert resp.status_code == 422
        assert "detail" in resp.json()

    def test_invalid_sort_returns_422(self, client: TestClient, mock_book_repo: AsyncMock) -> None:
        """Invalid sort value returns 422."""
        resp = client.get("/books/search?q=test&sort=invalid_sort_value")

        assert resp.status_code == 422
        body = resp.json()
        assert "detail" in body

    def test_pagination_has_next_true(self, client: TestClient, mock_book_repo: AsyncMock) -> None:
        """has_next is True when there are more pages."""
        books = [_make_book(i) for i in range(5)]
        paginated = Paginated(items=books, total=25, page=Page(limit=20, offset=0))
        mock_book_repo.search = AsyncMock(return_value=Ok(paginated))

        resp = client.get("/books/search?q=test&page=1&page_size=20")

        assert resp.status_code == 200
        data = resp.json()
        assert data["has_next"] is True
        assert data["page"] == 1

    def test_pagination_has_next_false(self, client: TestClient, mock_book_repo: AsyncMock) -> None:
        """has_next is False on the last page."""
        books = [_make_book(i) for i in range(5)]
        paginated = Paginated(items=books, total=5, page=Page(limit=20, offset=0))
        mock_book_repo.search = AsyncMock(return_value=Ok(paginated))

        resp = client.get("/books/search?q=test&page=1&page_size=20")

        assert resp.status_code == 200
        data = resp.json()
        assert data["has_next"] is False

    def test_empty_results(self, client: TestClient, mock_book_repo: AsyncMock) -> None:
        """No results returns empty array."""
        paginated: Paginated[object] = Paginated(items=[], total=0, page=Page(limit=20, offset=0))
        mock_book_repo.search = AsyncMock(return_value=Ok(paginated))

        resp = client.get("/books/search?q=nonexistent_xyz")

        assert resp.status_code == 200
        data = resp.json()
        assert data["results"] == []
        assert data["total"] == 0

    def test_repo_error_returns_500(self, client: TestClient, mock_book_repo: AsyncMock) -> None:
        """Repository error propagates as HTTP error."""
        mock_book_repo.search = AsyncMock(return_value=Err(AppError.INTERNAL))

        resp = client.get("/books/search?q=test")

        assert resp.status_code == 500

    @pytest.mark.parametrize("sort_val", ["relevance", "newest", "views", "downloads"])
    def test_valid_sort_values(self, client: TestClient, mock_book_repo: AsyncMock, sort_val: str) -> None:
        """All valid sort values are accepted."""
        paginated: Paginated[object] = Paginated(items=[], total=0, page=Page(limit=20, offset=0))
        mock_book_repo.search = AsyncMock(return_value=Ok(paginated))

        resp = client.get(f"/books/search?q=test&sort={sort_val}")

        assert resp.status_code == 200

    def test_search_dto_passed_to_repo(self, client: TestClient, mock_book_repo: AsyncMock) -> None:
        """Verify SearchQueryDTO is correctly constructed and passed."""
        paginated: Paginated[object] = Paginated(items=[], total=0, page=Page(limit=20, offset=0))
        mock_book_repo.search = AsyncMock(return_value=Ok(paginated))

        client.get("/books/search?q=arabic+book&category_id=3&page=2&page_size=10&sort=newest")

        mock_book_repo.search.assert_awaited_once()
        dto: SearchQueryDTO = mock_book_repo.search.call_args[0][0]
        assert isinstance(dto, SearchQueryDTO)
        assert dto.query == "arabic book"
        assert dto.filter_category_id == "3"
        assert dto.pagination.page == 2
        assert dto.pagination.page_size == 10
        assert dto.sort == "newest"
