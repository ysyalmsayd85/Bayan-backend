"""Unit tests for compliance, reviews, and notifications use cases."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from application.use_cases.compliance.list_content_reports_uc import (
    ListContentReportsInput,
    ListContentReportsOutput,
    ListContentReportsUseCase,
)
from application.use_cases.compliance.list_pending_submissions_uc import (
    ListPendingSubmissionsInput,
    ListPendingSubmissionsOutput,
    ListPendingSubmissionsUseCase,
)
from application.use_cases.notifications.delete_notification_uc import (
    DeleteNotificationInput,
    DeleteNotificationUseCase,
)
from application.use_cases.notifications.mark_all_notifications_read_uc import (
    MarkAllNotificationsReadInput,
    MarkAllNotificationsReadOutput,
    MarkAllNotificationsReadUseCase,
)
from application.use_cases.notifications.mark_notification_read_uc import (
    MarkNotificationReadInput,
    MarkNotificationReadUseCase,
)
from application.use_cases.reviews.delete_review_use_case import (
    DeleteReviewInput,
    DeleteReviewUseCase,
)
from application.use_cases.reviews.mark_helpful_use_case import (
    MarkHelpfulInput,
    MarkHelpfulOutput,
    MarkHelpfulUseCase,
)
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok

pytestmark = pytest.mark.asyncio


class TestListContentReportsUseCase:
    @pytest.fixture
    def use_case(self) -> ListContentReportsUseCase:
        return ListContentReportsUseCase(content_report_repo=AsyncMock())

    async def test_returns_reports(self, use_case: ListContentReportsUseCase) -> None:
        reports = [SimpleNamespace(id="1"), SimpleNamespace(id="2")]
        use_case._repo.list_open = AsyncMock(return_value=Ok(reports))
        result = await use_case(ListContentReportsInput(limit=10, offset=5))
        assert isinstance(result, Ok)
        output = result.unwrap()
        assert isinstance(output, ListContentReportsOutput)
        assert output.reports == reports
        use_case._repo.list_open.assert_awaited_once_with(limit=10, offset=5)

    async def test_empty_results(self, use_case: ListContentReportsUseCase) -> None:
        use_case._repo.list_open = AsyncMock(return_value=Ok([]))
        result = await use_case(ListContentReportsInput())
        assert isinstance(result, Ok)
        assert result.unwrap().reports == []

    async def test_repo_error(self, use_case: ListContentReportsUseCase) -> None:
        use_case._repo.list_open = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(ListContentReportsInput())
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.UNAVAILABLE


class TestListPendingSubmissionsUseCase:
    @pytest.fixture
    def use_case(self) -> ListPendingSubmissionsUseCase:
        return ListPendingSubmissionsUseCase(self_pub_repo=AsyncMock())

    async def test_returns_submissions(self, use_case: ListPendingSubmissionsUseCase) -> None:
        submissions = [SimpleNamespace(id="s1"), SimpleNamespace(id="s2")]
        use_case._repo.list_pending = AsyncMock(return_value=Ok(submissions))
        result = await use_case(ListPendingSubmissionsInput(limit=25, offset=10))
        assert isinstance(result, Ok)
        output = result.unwrap()
        assert isinstance(output, ListPendingSubmissionsOutput)
        assert output.submissions == submissions
        use_case._repo.list_pending.assert_awaited_once_with(limit=25, offset=10)

    async def test_empty_results(self, use_case: ListPendingSubmissionsUseCase) -> None:
        use_case._repo.list_pending = AsyncMock(return_value=Ok([]))
        result = await use_case(ListPendingSubmissionsInput())
        assert isinstance(result, Ok)
        assert result.unwrap().submissions == []

    async def test_repo_error(self, use_case: ListPendingSubmissionsUseCase) -> None:
        use_case._repo.list_pending = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(ListPendingSubmissionsInput())
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.UNAVAILABLE


class TestDeleteReviewUseCase:
    @pytest.fixture
    def use_case(self) -> DeleteReviewUseCase:
        return DeleteReviewUseCase(review_repo=AsyncMock())

    async def test_success(self, use_case: DeleteReviewUseCase) -> None:
        user_id = UserId("user-123")
        inp = DeleteReviewInput(review_id="rev-1", user_id=user_id)
        review = SimpleNamespace(user_id=user_id, book_id=7, rating=4)
        use_case._review_repo.get_review = AsyncMock(return_value=Ok(review))
        use_case._review_repo.delete_review = AsyncMock(return_value=Ok(None))
        # Stage 5.8: denormalized books aggregate must be decremented.
        use_case._review_repo.decrement_rating_stats = AsyncMock(return_value=Ok(None))
        result = await use_case(inp)
        assert isinstance(result, Ok)
        assert result.unwrap() is None
        use_case._review_repo.get_review.assert_awaited_once_with("rev-1")
        use_case._review_repo.delete_review.assert_awaited_once_with("rev-1", user_id)
        use_case._review_repo.decrement_rating_stats.assert_awaited_once_with(7, 4)

    async def test_forbidden_wrong_user(self, use_case: DeleteReviewUseCase) -> None:
        inp = DeleteReviewInput(review_id="rev-1", user_id=UserId("user-123"))
        review = SimpleNamespace(user_id=UserId("other-user"))
        use_case._review_repo.get_review = AsyncMock(return_value=Ok(review))
        result = await use_case(inp)
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.FORBIDDEN
        use_case._review_repo.delete_review.assert_not_called()

    async def test_review_not_found_error(self, use_case: DeleteReviewUseCase) -> None:
        inp = DeleteReviewInput(review_id="rev-404", user_id=UserId("user-123"))
        use_case._review_repo.get_review = AsyncMock(return_value=Err(AppError.NOT_FOUND))
        result = await use_case(inp)
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.NOT_FOUND
        use_case._review_repo.delete_review.assert_not_called()

    async def test_repo_error_on_delete(self, use_case: DeleteReviewUseCase) -> None:
        user_id = UserId("user-123")
        inp = DeleteReviewInput(review_id="rev-1", user_id=user_id)
        review = SimpleNamespace(user_id=user_id)
        use_case._review_repo.get_review = AsyncMock(return_value=Ok(review))
        use_case._review_repo.delete_review = AsyncMock(return_value=Err(AppError.INTERNAL))
        result = await use_case(inp)
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.INTERNAL


class TestMarkHelpfulUseCase:
    @pytest.fixture
    def use_case(self) -> MarkHelpfulUseCase:
        return MarkHelpfulUseCase(review_repo=AsyncMock())

    async def test_returns_count(self, use_case: MarkHelpfulUseCase) -> None:
        inp = MarkHelpfulInput(review_id="rev-1", user_id=UserId("user-123"))
        use_case._review_repo.mark_helpful = AsyncMock(return_value=Ok(5))
        result = await use_case(inp)
        assert isinstance(result, Ok)
        output = result.unwrap()
        assert isinstance(output, MarkHelpfulOutput)
        assert output.helpful_count == 5
        use_case._review_repo.mark_helpful.assert_awaited_once_with("rev-1", UserId("user-123"))

    async def test_repo_error(self, use_case: MarkHelpfulUseCase) -> None:
        inp = MarkHelpfulInput(review_id="rev-1", user_id=UserId("user-123"))
        use_case._review_repo.mark_helpful = AsyncMock(return_value=Err(AppError.INTERNAL))
        result = await use_case(inp)
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.INTERNAL


class TestDeleteNotificationUseCase:
    @pytest.fixture
    def use_case(self) -> DeleteNotificationUseCase:
        return DeleteNotificationUseCase(notification_repo=AsyncMock())

    async def test_success(self, use_case: DeleteNotificationUseCase) -> None:
        inp = DeleteNotificationInput(notification_id="notif-1", user_id=UserId("user-123"))
        use_case._notification_repo.delete = AsyncMock(return_value=Ok(None))
        result = await use_case(inp)
        assert isinstance(result, Ok)
        assert result.unwrap() is None
        use_case._notification_repo.delete.assert_awaited_once_with("notif-1", UserId("user-123"))

    async def test_repo_error(self, use_case: DeleteNotificationUseCase) -> None:
        inp = DeleteNotificationInput(notification_id="notif-1", user_id=UserId("user-123"))
        use_case._notification_repo.delete = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(inp)
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.UNAVAILABLE


class TestMarkAllNotificationsReadUseCase:
    @pytest.fixture
    def use_case(self) -> MarkAllNotificationsReadUseCase:
        return MarkAllNotificationsReadUseCase(notification_repo=AsyncMock())

    async def test_returns_count(self, use_case: MarkAllNotificationsReadUseCase) -> None:
        inp = MarkAllNotificationsReadInput(user_id=UserId("user-123"))
        use_case._notification_repo.mark_all_read = AsyncMock(return_value=Ok(3))
        result = await use_case(inp)
        assert isinstance(result, Ok)
        output = result.unwrap()
        assert isinstance(output, MarkAllNotificationsReadOutput)
        assert output.updated == 3
        use_case._notification_repo.mark_all_read.assert_awaited_once_with(UserId("user-123"))

    async def test_repo_error(self, use_case: MarkAllNotificationsReadUseCase) -> None:
        inp = MarkAllNotificationsReadInput(user_id=UserId("user-123"))
        use_case._notification_repo.mark_all_read = AsyncMock(return_value=Err(AppError.INTERNAL))
        result = await use_case(inp)
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.INTERNAL


class TestMarkNotificationReadUseCase:
    @pytest.fixture
    def use_case(self) -> MarkNotificationReadUseCase:
        return MarkNotificationReadUseCase(notification_repo=AsyncMock())

    async def test_success(self, use_case: MarkNotificationReadUseCase) -> None:
        inp = MarkNotificationReadInput(notification_id="notif-1", user_id=UserId("user-123"))
        use_case._notification_repo.mark_read = AsyncMock(return_value=Ok(None))
        result = await use_case(inp)
        assert isinstance(result, Ok)
        assert result.unwrap() is None
        use_case._notification_repo.mark_read.assert_awaited_once_with("notif-1", UserId("user-123"))

    async def test_repo_error(self, use_case: MarkNotificationReadUseCase) -> None:
        inp = MarkNotificationReadInput(notification_id="notif-1", user_id=UserId("user-123"))
        use_case._notification_repo.mark_read = AsyncMock(return_value=Err(AppError.NOT_FOUND))
        result = await use_case(inp)
        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.NOT_FOUND
