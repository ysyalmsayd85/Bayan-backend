"""Tests for the request book use case."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from application.use_cases.request_book_use_case import (
    RequestBookInput,
    RequestBookUseCase,
)
from domain.entities.book_request import BookRequest, RequestStatus
from shared.errors import AppError
from shared.ids import BookId, RequestId, UserId
from shared.result import Err, Ok
from tests.conftest import DEFAULT_TEST_TENANT

pytestmark = pytest.mark.asyncio


class TestRequestBookUseCase:
    """Tests for RequestBookUseCase."""

    @pytest.fixture
    def use_case(self) -> RequestBookUseCase:
        """Set up a RequestBookUseCase with mocked repos."""
        request_repo = AsyncMock()
        daily_queue_repo = AsyncMock()
        quota_port = AsyncMock()
        tenant_repo = AsyncMock()
        return RequestBookUseCase(
            request_repo=request_repo,
            daily_queue_repo=daily_queue_repo,
            quota_port=quota_port,
            tenant_repo=tenant_repo,
        )

    async def test_banned_user_rejected(self, use_case: RequestBookUseCase) -> None:
        """Reject a banned user's request."""
        result = await use_case(
            RequestBookInput(
                user_id=UserId("1"),
                book_id=BookId(101),
                user_is_banned=True,
            )
        )
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.UNAVAILABLE

    async def test_duplicate_request_returns_idempotent(self, use_case: RequestBookUseCase) -> None:
        """Return idempotent result for an existing duplicate request."""
        existing = BookRequest(
            id=RequestId("00000000-0000-0000-0000-000000000001"),
            user_id=UserId("1"),
            book_id=BookId(101),
            status=RequestStatus.PENDING,
            tenant_id=DEFAULT_TEST_TENANT,
        )
        use_case._request_repo.find_by_user_and_book = AsyncMock(  # type: ignore[method-assign]
            return_value=Ok(existing)
        )
        result = await use_case(RequestBookInput(user_id=UserId("1"), book_id=BookId(101)))
        assert isinstance(result, Ok)
        output = result.unwrap()
        assert output.is_new is False

    async def test_new_request_saves_and_enqueues(self, use_case: RequestBookUseCase) -> None:
        """Save a new request and enqueue it."""
        use_case._request_repo.find_by_user_and_book = AsyncMock(  # type: ignore[method-assign]
            return_value=Ok(None)
        )
        use_case._request_repo.save = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]
        use_case._daily_queue_repo.enqueue = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]

        result = await use_case(RequestBookInput(user_id=UserId("1"), book_id=BookId(101)))
        assert isinstance(result, Ok)
        output = result.unwrap()
        assert output.is_new is True
        assert str(output.request.user_id) == "1"
        assert output.request.book_id == 101
        assert output.request.status is RequestStatus.PENDING

    async def test_save_failure_propagates(self, use_case: RequestBookUseCase) -> None:
        """Propagate an error when saving fails."""
        use_case._request_repo.find_by_user_and_book = AsyncMock(  # type: ignore[method-assign]
            return_value=Ok(None)
        )
        use_case._request_repo.save = AsyncMock(  # type: ignore[method-assign]
            return_value=Err(AppError.INTERNAL)
        )
        result = await use_case(RequestBookInput(user_id=UserId("1"), book_id=BookId(101)))
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.INTERNAL

    async def test_enqueue_failure_propagates(self, use_case: RequestBookUseCase) -> None:
        """Propagate an error when enqueuing fails."""
        use_case._request_repo.find_by_user_and_book = AsyncMock(  # type: ignore[method-assign]
            return_value=Ok(None)
        )
        use_case._request_repo.save = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]
        use_case._daily_queue_repo.enqueue = AsyncMock(  # type: ignore[method-assign]
            return_value=Err(AppError.UNAVAILABLE)
        )
        result = await use_case(RequestBookInput(user_id=UserId("1"), book_id=BookId(101)))
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.UNAVAILABLE

    async def test_duplicate_check_failure_still_proceeds(self, use_case: RequestBookUseCase) -> None:
        """Proceed with the request even when the duplicate check fails."""
        use_case._request_repo.find_by_user_and_book = AsyncMock(  # type: ignore[method-assign]
            return_value=Err(AppError.INTERNAL)
        )
        use_case._request_repo.save = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]
        use_case._daily_queue_repo.enqueue = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]

        result = await use_case(RequestBookInput(user_id=UserId("1"), book_id=BookId(101)))
        assert isinstance(result, Ok)
        assert result.unwrap().is_new is True

    async def test_freeform_request_saves_returns_ok(self, use_case: RequestBookUseCase) -> None:
        """Save a free-form request (book_id=None) and return Ok without enqueuing."""
        use_case._request_repo.find_by_user_and_book = AsyncMock(  # type: ignore[method-assign]
            return_value=Ok(None)
        )
        use_case._request_repo.save = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]
        use_case._daily_queue_repo.enqueue = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]

        result = await use_case(
            RequestBookInput(
                user_id=UserId("1"),
                book_id=None,
                title="كتاب غير موجود",
                author="مؤلف غير معروف",
                notes="أبحث عن هذا الكتاب",
            )
        )
        assert isinstance(result, Ok)
        output = result.unwrap()
        assert output.is_new is True
        assert output.request.book_id is None
        assert output.request.title == "كتاب غير موجود"
        assert output.request.author == "مؤلف غير معروف"
        assert output.queue_item is None
        # enqueue should NOT have been called for free-form requests
        use_case._daily_queue_repo.enqueue.assert_not_called()

    async def test_forwards_title_author_to_queue(self, use_case: RequestBookUseCase) -> None:
        """Forward the book title and author to the queue item."""
        use_case._request_repo.find_by_user_and_book = AsyncMock(  # type: ignore[method-assign]
            return_value=Ok(None)
        )
        use_case._request_repo.save = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]
        use_case._daily_queue_repo.enqueue = AsyncMock(return_value=Ok(None))  # type: ignore[method-assign]

        result = await use_case(
            RequestBookInput(
                user_id=UserId("1"),
                book_id=BookId(101),
                title="الخيميائي",
                author="باولو كويلو",
            )
        )
        assert isinstance(result, Ok)
        output = result.unwrap()
        assert output.queue_item.title == "الخيميائي"
        assert output.queue_item.author == "باولو كويلو"
