"""Tests for the run daily discovery use case."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from application.ports.external.discovery_port import DiscoveredBook
from application.use_cases.run_daily_discovery_use_case import (
    RunDailyDiscoveryUseCase,
)
from shared.errors import AppError
from shared.ids import BookId
from shared.result import Err, Ok
from tests.conftest import DEFAULT_TEST_TENANT

pytestmark = pytest.mark.asyncio


def _make_discovered(
    title: str = "كتاب التجارب",
    author: str = "مؤلف",
    subject: str = "physics",
    category_id: int = 24,
    score: float = 5.0,
) -> DiscoveredBook:
    """Create a DiscoveredBook with the given attributes."""
    return DiscoveredBook(
        title=title,
        author=author,
        subject=subject,
        category_id=category_id,
        score=score,
        languages=("ar",),
        pub_year=2024,
        work_key="/works/OL123",
    )


class TestRunDailyDiscoveryUseCase:
    """Tests for RunDailyDiscoveryUseCase."""

    @pytest.fixture(autouse=True)
    def _patch_settings(self) -> None:
        with patch("application.use_cases.run_daily_discovery_use_case.get_settings") as mock:
            mock.return_value.ENVIRONMENT = "development"
            yield

    @pytest.fixture
    def use_case(self) -> RunDailyDiscoveryUseCase:
        """Fixture that returns a RunDailyDiscoveryUseCase with mocked dependencies."""
        discovery = AsyncMock()
        book_repo = AsyncMock()
        queue_repo = AsyncMock()
        cache = AsyncMock()
        cache.get = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]
        return RunDailyDiscoveryUseCase(
            tenant_id=DEFAULT_TEST_TENANT,
            discovery=discovery,
            book_repo=book_repo,
            queue_repo=queue_repo,
            cache=cache,
            queue_maxsize=10,
            api_concurrency=1,
            page_size=5,
            min_score=0.0,
        )

    async def test_empty_subjects_map_returns_ok(self, use_case: RunDailyDiscoveryUseCase) -> None:
        """An empty subjects map should return OK with zero subjects processed."""
        result = await use_case(subjects_map={})
        assert isinstance(result, Ok)
        report = result.unwrap()
        assert report.subjects_processed == 0

    async def test_happy_path_discovery_and_persist(self, use_case: RunDailyDiscoveryUseCase) -> None:
        """Books should be discovered and persisted successfully."""
        discovered = [_make_discovered()]
        use_case._discovery.discover_subject = AsyncMock(return_value=Ok(discovered))  # type: ignore[method-assign]
        use_case._book_repo.add = AsyncMock(return_value=Ok(BookId(42)))  # type: ignore[method-assign]
        use_case._queue_repo.enqueue = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]
        use_case._cache.get = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]
        use_case._cache.set = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]

        result = await use_case(subjects_map={24: "physics"})
        assert isinstance(result, Ok)
        report = result.unwrap()
        assert report.subjects_processed == 1
        assert report.books_discovered == 1
        assert report.books_inserted == 1
        assert report.queue_items_enqueued == 1
        assert report.subjects_failed == 0

    async def test_duplicate_book_conflict(self, use_case: RunDailyDiscoveryUseCase) -> None:
        """Duplicate books should be skipped with a conflict status."""
        discovered = [_make_discovered()]
        use_case._discovery.discover_subject = AsyncMock(return_value=Ok(discovered))  # type: ignore[method-assign]
        use_case._book_repo.add = AsyncMock(return_value=Err(AppError.CONFLICT))  # type: ignore[method-assign]
        use_case._cache.get = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]
        use_case._cache.set = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]

        result = await use_case(subjects_map={24: "physics"})
        assert isinstance(result, Ok)
        report = result.unwrap()
        assert report.books_skipped_duplicate == 1
        assert report.books_inserted == 0

    async def test_discovery_returns_error(self, use_case: RunDailyDiscoveryUseCase) -> None:
        """When discovery returns an error, the subject should be marked as failed."""
        use_case._discovery.discover_subject = AsyncMock(  # type: ignore[method-assign]
            return_value=Err(AppError.EXTERNAL_ERROR)
        )
        use_case._cache.get = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]
        use_case._cache.set = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]

        result = await use_case(subjects_map={24: "physics"})
        assert isinstance(result, Ok)
        report = result.unwrap()
        assert report.subjects_failed == 1
        assert "physics" in report.errors_by_subject

    async def test_empty_discovery_results(self, use_case: RunDailyDiscoveryUseCase) -> None:
        """Empty discovery results should report zero books discovered."""
        use_case._discovery.discover_subject = AsyncMock(return_value=Ok([]))  # type: ignore[method-assign]
        use_case._cache.get = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]
        use_case._cache.set = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]

        result = await use_case(subjects_map={24: "physics"})
        assert isinstance(result, Ok)
        report = result.unwrap()
        assert report.subjects_processed == 1
        assert report.books_discovered == 0

    async def test_cache_read_error_uses_offset_zero(self, use_case: RunDailyDiscoveryUseCase) -> None:
        """A cache read error should use offset zero and proceed."""
        use_case._discovery.discover_subject = AsyncMock(  # type: ignore[method-assign]
            return_value=Ok([_make_discovered()])
        )
        use_case._book_repo.add = AsyncMock(return_value=Ok(BookId(42)))  # type: ignore[method-assign]
        use_case._queue_repo.enqueue = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]
        use_case._cache.get = AsyncMock(return_value=Err(AppError.UNAVAILABLE))  # type: ignore[method-assign]
        use_case._cache.set = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]

        result = await use_case(subjects_map={24: "physics"})
        assert isinstance(result, Ok)
        assert result.unwrap().books_discovered == 1

    async def test_queue_conflict_skipped(self, use_case: RunDailyDiscoveryUseCase) -> None:
        """A queue conflict should be skipped without failing the whole run."""
        discovered = [_make_discovered()]
        use_case._discovery.discover_subject = AsyncMock(return_value=Ok(discovered))  # type: ignore[method-assign]
        use_case._book_repo.add = AsyncMock(return_value=Ok(BookId(42)))  # type: ignore[method-assign]
        use_case._queue_repo.enqueue = AsyncMock(return_value=Err(AppError.CONFLICT))  # type: ignore[method-assign]
        use_case._cache.get = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]
        use_case._cache.set = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]

        result = await use_case(subjects_map={24: "physics"})
        assert isinstance(result, Ok)
        report = result.unwrap()
        assert report.queue_items_skipped == 1
        assert report.queue_items_enqueued == 0

    async def test_permanent_enqueue_failure_rolls_back_book(self, use_case: RunDailyDiscoveryUseCase) -> None:
        """DD1: a permanently failing enqueue should delete the orphaned book.

        The book was already inserted (book_id returned) but the daily-queue
        enqueue never succeeds — the pipeline must roll the phantom book back
        instead of leaving an unreachable orphan that consumes a book_hash slot.
        """
        discovered = [_make_discovered()]
        use_case._discovery.discover_subject = AsyncMock(return_value=Ok(discovered))  # type: ignore[method-assign]
        use_case._book_repo.add = AsyncMock(return_value=Ok(BookId(42)))  # type: ignore[method-assign]
        use_case._book_repo.delete = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]
        use_case._queue_repo.enqueue = AsyncMock(return_value=Err(AppError.UNAVAILABLE))  # type: ignore[method-assign]
        use_case._cache.get = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]
        use_case._cache.set = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]

        with patch("application.use_cases.run_daily_discovery_use_case.asyncio.sleep", AsyncMock()):
            result = await use_case(subjects_map={24: "physics"})
        assert isinstance(result, Ok)
        report = result.unwrap()
        assert report.queue_items_enqueued == 0
        assert report.books_inserted == 0
        use_case._book_repo.delete.assert_awaited_once_with(42)
