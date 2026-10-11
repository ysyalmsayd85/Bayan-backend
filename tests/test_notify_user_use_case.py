"""Tests for the notify user use case."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from application.use_cases.notify_user_use_case import (
    NotifyUsersInput,
    NotifyUsersUseCase,
)
from domain.entities.book import Book
from domain.entities.book_request import BookRequest, RequestStatus
from shared.errors import AppError
from shared.ids import BookId, RequestId, UserId
from shared.result import Err, Ok
from tests.conftest import DEFAULT_TEST_TENANT

pytestmark = pytest.mark.asyncio


class TestNotifyUsersUseCase:
    """Tests for NotifyUsersUseCase."""

    @pytest.fixture
    def use_case(self) -> NotifyUsersUseCase:
        """Set up a NotifyUsersUseCase with mocked repos."""
        request_repo = AsyncMock()
        book_repo = AsyncMock()
        return NotifyUsersUseCase(request_repo=request_repo, book_repo=book_repo)

    @pytest.fixture
    def sample_book(self) -> Book:
        """Create a sample book fixture."""
        return Book(tenant_id=DEFAULT_TEST_TENANT, id=BookId(101), title="الخيميائي", author="باولو كويلو")

    @pytest.fixture
    def pending_request(self) -> BookRequest:
        """Create a pending book request fixture."""
        return BookRequest(
            tenant_id=DEFAULT_TEST_TENANT,
            id=RequestId("req123"),
            user_id=UserId("1"),
            book_id=BookId(101),
            status=RequestStatus.PENDING,
        )

    async def test_no_pending_requests_returns_empty(self, use_case: NotifyUsersUseCase, sample_book: Book) -> None:
        """Return empty intents when no pending requests exist."""
        use_case._book_repo.get_by_id = AsyncMock(return_value=Ok(sample_book))  # type: ignore[method-assign]
        use_case._request_repo.get_pending_requests_for_book = AsyncMock(  # type: ignore[method-assign]
            return_value=Ok([])
        )
        result = await use_case(NotifyUsersInput(book_id=BookId(101)))
        assert isinstance(result, Ok)
        output = result.unwrap()
        assert output.intents == []
        assert output.pending_count == 0

    async def test_resolves_pending_requests(
        self, use_case: NotifyUsersUseCase, sample_book: Book, pending_request: BookRequest
    ) -> None:
        """Resolve pending requests into notification intents."""
        use_case._book_repo.get_by_id = AsyncMock(return_value=Ok(sample_book))  # type: ignore[method-assign]
        use_case._request_repo.get_pending_requests_for_book = AsyncMock(  # type: ignore[method-assign]
            return_value=Ok([pending_request])
        )
        result = await use_case(NotifyUsersInput(book_id=BookId(101)))
        assert isinstance(result, Ok)
        output = result.unwrap()
        assert len(output.intents) == 1
        assert output.pending_count == 1
        intent = output.intents[0]
        assert str(intent.user_id) == "1"
        assert intent.title == "الخيميائي"

    async def test_uses_provided_file_url(
        self, use_case: NotifyUsersUseCase, sample_book: Book, pending_request: BookRequest
    ) -> None:
        """Use the provided file URL for notification."""
        use_case._book_repo.get_by_id = AsyncMock(return_value=Ok(sample_book))  # type: ignore[method-assign]
        use_case._request_repo.get_pending_requests_for_book = AsyncMock(  # type: ignore[method-assign]
            return_value=Ok([pending_request])
        )
        result = await use_case(NotifyUsersInput(book_id=BookId(101), file_url="https://r2.example/b.epub"))
        assert isinstance(result, Ok)
        intent = result.unwrap().intents[0]
        assert intent.file_url == "https://r2.example/b.epub"

    async def test_falls_back_to_book_file_url(
        self, use_case: NotifyUsersUseCase, pending_request: BookRequest
    ) -> None:
        """Fall back to the book's file URL when none is provided."""
        book = Book(
            tenant_id=DEFAULT_TEST_TENANT, id=BookId(101), title="t", author="a", file_url="https://r2.example/b.epub"
        )
        use_case._book_repo.get_by_id = AsyncMock(return_value=Ok(book))  # type: ignore[method-assign]
        use_case._request_repo.get_pending_requests_for_book = AsyncMock(  # type: ignore[method-assign]
            return_value=Ok([pending_request])
        )
        result = await use_case(NotifyUsersInput(book_id=BookId(101)))
        assert isinstance(result, Ok)
        intent = result.unwrap().intents[0]
        assert intent.file_url == "https://r2.example/b.epub"

    async def test_book_not_found_propagates_error(self, use_case: NotifyUsersUseCase) -> None:
        """Propagate an error when the book is not found."""
        use_case._book_repo.get_by_id = AsyncMock(  # type: ignore[method-assign]
            return_value=Err(AppError.NOT_FOUND)
        )
        result = await use_case(NotifyUsersInput(book_id=BookId(999)))
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.NOT_FOUND

    async def test_pending_requests_query_failure_propagates(
        self, use_case: NotifyUsersUseCase, sample_book: Book
    ) -> None:
        """Propagate an error when the pending requests query fails."""
        use_case._book_repo.get_by_id = AsyncMock(return_value=Ok(sample_book))  # type: ignore[method-assign]
        use_case._request_repo.get_pending_requests_for_book = AsyncMock(  # type: ignore[method-assign]
            return_value=Err(AppError.INTERNAL)
        )
        result = await use_case(NotifyUsersInput(book_id=BookId(101)))
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.INTERNAL

    async def test_passes_legacy_file_id(self, use_case: NotifyUsersUseCase, pending_request: BookRequest) -> None:
        """Pass the legacy file ID through to the intent."""
        book = Book(tenant_id=DEFAULT_TEST_TENANT, id=BookId(101), title="t", author="a", file_id="tg123")
        use_case._book_repo.get_by_id = AsyncMock(return_value=Ok(book))  # type: ignore[method-assign]
        use_case._request_repo.get_pending_requests_for_book = AsyncMock(  # type: ignore[method-assign]
            return_value=Ok([pending_request])
        )
        result = await use_case(NotifyUsersInput(book_id=BookId(101), cached_file_id="tg456"))
        intent = result.unwrap().intents[0]
        assert intent.legacy_file_id == "tg456"

    async def test_multi_intent_resolution(self, use_case: NotifyUsersUseCase, sample_book: Book) -> None:
        """Resolve multiple pending requests into multiple intents."""
        requests = [
            BookRequest(
                tenant_id=DEFAULT_TEST_TENANT,
                id=RequestId(f"req{i}"),
                user_id=UserId(str(i)),
                book_id=BookId(101),
                status=RequestStatus.PENDING,
            )
            for i in range(1, 4)
        ]
        use_case._book_repo.get_by_id = AsyncMock(return_value=Ok(sample_book))  # type: ignore[method-assign]
        use_case._request_repo.get_pending_requests_for_book = AsyncMock(  # type: ignore[method-assign]
            return_value=Ok(requests)
        )
        result = await use_case(NotifyUsersInput(book_id=BookId(101)))
        assert isinstance(result, Ok)
        assert len(result.unwrap().intents) == 3
