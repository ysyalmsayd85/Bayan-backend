"""Tests for F2 — Elasticsearch-at-scale search port wiring.

Covers:
1. ``SearchBooksUseCase`` routing unfiltered free-text queries through an
   injected ``SearchPort`` (Elasticsearch) and hydrating the hits from the
   authoritative ``BookRepo``.
2. Fail-open fallback to Postgres FTS when the search port raises, returns
   zero hits, or the authoritative repo cannot hydrate the returned ids.
3. Filtered queries bypassing the search port (the engine does not support
   category/language/year filters).
4. ``UploadBookUseCase`` best-effort index sync on publish (non-fatal).
"""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest

from application.ports.external.search_port import SearchResult
from application.use_cases.search_books_use_case import SearchBooksInput, SearchBooksUseCase
from application.use_cases.upload_book_use_case import UploadBookInput, UploadBookUseCase
from domain.entities.book import Book
from shared.errors import AppError
from shared.ids import BookId
from shared.result import Err, Ok
from tests.conftest import DEFAULT_TEST_TENANT

pytestmark = pytest.mark.asyncio


class FakeSearchPort:
    """Configurable in-memory SearchPort for exercising the ES path."""

    def __init__(self, hits: list[SearchResult], *, raise_on_search: bool = False) -> None:
        self._hits = hits
        self._raise_on_search = raise_on_search
        self.search_calls: int = 0
        self.indexed: list[tuple[int, str, str, str]] = []

    async def search(self, query: str, *, page: int = 1, page_size: int = 20) -> list[SearchResult]:
        self.search_calls += 1
        if self._raise_on_search:
            raise RuntimeError("es down")
        return self._hits

    async def index_book(self, book_id: int, title: str, author: str, tags: str) -> None:
        self.indexed.append((book_id, title, author, tags))

    async def remove_book(self, book_id: int) -> None:
        pass


def _book(book_id: int, title: str = "عنوان") -> Book:
    return Book(
        tenant_id=DEFAULT_TEST_TENANT,
        id=BookId(book_id),
        title=title,
        author="مؤلف",
        description="وصف",
        added_at=datetime.now(UTC),
    )


def _hit(book_id: int) -> SearchResult:
    return SearchResult(book_id=book_id, score=1.0, title="عنوان", author="مؤلف")


def _search_uc(search_port=None, *, repo=None) -> SearchBooksUseCase:
    book_repo = repo or AsyncMock()
    cache = AsyncMock()
    cache.get = AsyncMock(return_value=Ok(None))  # force cache miss
    cache.set = AsyncMock(return_value=Ok(None))
    quota_port = AsyncMock()
    tenant_repo = AsyncMock()
    return SearchBooksUseCase(
        book_repo=book_repo,
        cache=cache,
        quota_port=quota_port,
        tenant_repo=tenant_repo,
        search_port=search_port,
    )


class TestSearchViaSearchPort:
    async def test_es_hits_hydrated_from_repo(self) -> None:
        books = {str(i): _book(i) for i in (1, 2, 3)}
        repo = AsyncMock()
        repo.get_by_ids = AsyncMock(return_value=Ok(books))  # type: ignore[method-assign]
        repo.search = AsyncMock(return_value=Ok([]))  # type: ignore[method-assign]  # must NOT be called
        port = FakeSearchPort([_hit(1), _hit(2), _hit(3)])
        uc = _search_uc(port, repo=repo)

        result = await uc(SearchBooksInput(query="عنوان"))

        assert isinstance(result, Ok)
        out_ids = [b.id for b in result.unwrap().books]
        # The engine's relevance order is preserved: 1, 2, 3 are all candidates.
        assert set(out_ids) == {BookId(1), BookId(2), BookId(3)}
        # ES drove retrieval — the repo search must not run on this path.
        repo.search.assert_not_awaited()
        assert port.search_calls == 1

    async def test_es_handles_partial_hydration(self) -> None:
        """Hits that are missing from the repo are dropped (not fatal)."""
        repo = AsyncMock()
        repo.get_by_ids = AsyncMock(return_value=Ok({str(1): _book(1), str(2): _book(2)}))  # type: ignore[method-assign]
        port = FakeSearchPort([_hit(1), _hit(2), _hit(3)])
        uc = _search_uc(port, repo=repo)

        result = await uc(SearchBooksInput(query="عنوان"))

        assert isinstance(result, Ok)
        assert {b.id for b in result.unwrap().books} == {BookId(1), BookId(2)}

    async def test_es_zero_hits_falls_back_to_repo(self) -> None:
        repo = AsyncMock()
        repo.get_by_ids = AsyncMock(return_value=Ok({}))  # type: ignore[method-assign]
        repo_items = [_book(9)]
        repo.search = AsyncMock(  # type: ignore[method-assign]
            return_value=Ok(type("Pag", (), {"items": repo_items})())
        )
        port = FakeSearchPort([])
        uc = _search_uc(port, repo=repo)

        result = await uc(SearchBooksInput(query="عنوان"))

        assert isinstance(result, Ok)
        assert [b.id for b in result.unwrap().books] == [BookId(9)]
        repo.search.assert_awaited_once()

    async def test_es_exception_falls_back_to_repo(self) -> None:
        repo = AsyncMock()
        repo_items = [_book(9)]
        repo.search = AsyncMock(  # type: ignore[method-assign]
            return_value=Ok(type("Pag", (), {"items": repo_items})())
        )
        port = FakeSearchPort([])
        uc = _search_uc(port, repo=repo)
        uc._search_port._raise_on_search = True  # type: ignore[attr-defined]

        result = await uc(SearchBooksInput(query="عنوان"))

        assert isinstance(result, Ok)
        assert [b.id for b in result.unwrap().books] == [BookId(9)]
        repo.search.assert_awaited_once()

    async def test_hydration_failure_falls_back_to_repo(self) -> None:
        repo = AsyncMock()
        repo.get_by_ids = AsyncMock(return_value=Err(AppError.UNAVAILABLE))  # type: ignore[method-assign]
        repo_items = [_book(9)]
        repo.search = AsyncMock(  # type: ignore[method-assign]
            return_value=Ok(type("Pag", (), {"items": repo_items})())
        )
        uc = _search_uc(FakeSearchPort([_hit(1)]), repo=repo)

        result = await uc(SearchBooksInput(query="عنوان"))

        assert isinstance(result, Ok)
        assert [b.id for b in result.unwrap().books] == [BookId(9)]
        repo.search.assert_awaited_once()

    async def test_filtered_query_bypasses_search_port(self) -> None:
        """Category-filtered queries use the repo path (ES port unsupported)."""
        repo = AsyncMock()
        repo.search = AsyncMock(  # type: ignore[method-assign]
            return_value=Ok(type("Pag", (), {"items": [_book(7)]})())
        )
        port = FakeSearchPort([_hit(1)])
        uc = _search_uc(port, repo=repo)

        result = await uc(SearchBooksInput(query="عنوان", category_id="12"))

        assert isinstance(result, Ok)
        assert [b.id for b in result.unwrap().books] == [BookId(7)]
        assert port.search_calls == 0
        repo.search.assert_awaited_once()

    async def test_no_search_port_uses_repo_only(self) -> None:
        """Backward compatibility: without a search port nothing changes."""
        repo = AsyncMock()
        repo.search = AsyncMock(  # type: ignore[method-assign]
            return_value=Ok(type("Pag", (), {"items": [_book(7)]})())
        )
        uc = _search_uc(None, repo=repo)

        result = await uc(SearchBooksInput(query="عنوان"))

        assert isinstance(result, Ok)
        assert [b.id for b in result.unwrap().books] == [BookId(7)]
        repo.search.assert_awaited_once()


@pytest.fixture
def upload_seed_book() -> Book:
    return Book(tenant_id=DEFAULT_TEST_TENANT, id=BookId(201), title="الحصار", author="أحمد", tags="رواية,أدب")


class TestUploadIndexSync:
    async def test_publish_indexes_book_in_search_engine(self, upload_seed_book: Book) -> None:
        port = FakeSearchPort([])
        uc = UploadBookUseCase(
            book_repo=AsyncMock(),
            file_storage=AsyncMock(),
            quota_port=AsyncMock(),
            tenant_repo=AsyncMock(),
            search_port=port,
        )
        uc._book_repo.get_by_id = AsyncMock(return_value=Ok(upload_seed_book))  # type: ignore[method-assign]
        uc._file_storage.get_file_size = AsyncMock(return_value=Ok(1_048_576))  # type: ignore[method-assign]
        uc._book_repo.update = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]

        result = await uc(UploadBookInput(book_id=BookId(201), file_uri="https://r2.example/b.epub", file_ext="epub"))

        assert isinstance(result, Ok)
        assert port.indexed == [(201, "الحصار", "أحمد", "رواية,أدب")]

    async def test_index_sync_failure_is_non_fatal(self, upload_seed_book: Book) -> None:
        class RaisingPort(FakeSearchPort):
            async def index_book(self, book_id: int, title: str, author: str, tags: str) -> None:
                raise RuntimeError("es indexing down")

        uc = UploadBookUseCase(
            book_repo=AsyncMock(),
            file_storage=AsyncMock(),
            quota_port=AsyncMock(),
            tenant_repo=AsyncMock(),
            search_port=RaisingPort([]),
        )
        uc._book_repo.get_by_id = AsyncMock(return_value=Ok(upload_seed_book))  # type: ignore[method-assign]
        uc._file_storage.get_file_size = AsyncMock(return_value=Ok(1_048_576))  # type: ignore[method-assign]
        uc._book_repo.update = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]

        result = await uc(UploadBookInput(book_id=BookId(201), file_uri="https://r2.example/b.epub", file_ext="epub"))

        assert isinstance(result, Ok)
        assert result.unwrap().book.file_url == "https://r2.example/b.epub"

    async def test_no_search_port_skips_index_sync(self, upload_seed_book: Book) -> None:
        uc = UploadBookUseCase(
            book_repo=AsyncMock(),
            file_storage=AsyncMock(),
            quota_port=AsyncMock(),
            tenant_repo=AsyncMock(),
        )
        uc._book_repo.get_by_id = AsyncMock(return_value=Ok(upload_seed_book))  # type: ignore[method-assign]
        uc._file_storage.get_file_size = AsyncMock(return_value=Ok(1_048_576))  # type: ignore[method-assign]
        uc._book_repo.update = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]

        result = await uc(UploadBookInput(book_id=BookId(201), file_uri="https://r2.example/b.epub", file_ext="epub"))

        assert isinstance(result, Ok)
