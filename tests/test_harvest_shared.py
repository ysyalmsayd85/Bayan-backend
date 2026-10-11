"""Tests for application/use_cases/harvest_shared.py."""

from __future__ import annotations

from application.use_cases.harvest_shared import (
    HarvestBookInput,
    HarvestBookOutput,
    HarvestFailureReport,
    is_retryable,
)
from shared.errors import AppError


class TestIsRetryable:
    def test_rate_limited_is_retryable(self) -> None:
        assert is_retryable(AppError.RATE_LIMITED) is True

    def test_unavailable_is_retryable(self) -> None:
        assert is_retryable(AppError.UNAVAILABLE) is True

    def test_external_error_is_retryable(self) -> None:
        assert is_retryable(AppError.EXTERNAL_ERROR) is True

    def test_internal_is_retryable(self) -> None:
        assert is_retryable(AppError.INTERNAL) is True

    def test_not_found_is_terminal(self) -> None:
        assert is_retryable(AppError.NOT_FOUND) is False

    def test_invalid_input_is_terminal(self) -> None:
        assert is_retryable(AppError.INVALID_INPUT) is False

    def test_conflict_is_terminal(self) -> None:
        assert is_retryable(AppError.CONFLICT) is False

    def test_forbidden_is_terminal(self) -> None:
        assert is_retryable(AppError.FORBIDDEN) is False

    def test_quota_exceeded_is_terminal(self) -> None:
        assert is_retryable(AppError.QUOTA_EXCEEDED) is False

    def test_storage_unavailable_is_terminal(self) -> None:
        assert is_retryable(AppError.STORAGE_UNAVAILABLE) is False

    def test_file_too_large_is_terminal(self) -> None:
        assert is_retryable(AppError.FILE_TOO_LARGE) is False


class TestHarvestDTOs:
    def test_harvest_book_input(self) -> None:
        from domain.entities.book_request import RequestStatus
        from domain.entities.daily_queue_item import DailyQueueItem, QueueSource

        item = DailyQueueItem(
            tenant_id="t1", id="q1", source="daily_discovery", status=RequestStatus.PENDING, title="Test"
        )
        inp = HarvestBookInput(queue_item=item, book_title="Test", book_author="Auth")
        assert inp.book_title == "Test"
        assert inp.admin_user_id is None

    def test_harvest_book_output(self) -> None:
        out = HarvestBookOutput(
            book_id=1,
            file_url="https://example.com/book.pdf",
            file_size_mb=1.5,
            pending_notify_count=3,
            audit_event_id="audit1",
        )
        assert out.file_url == "https://example.com/book.pdf"
        assert out.file_size_mb == 1.5

    def test_harvest_failure_report_defaults(self) -> None:
        report = HarvestFailureReport(
            book_id=1,
            queue_id="q1",
            stage="search",
            error=AppError.NOT_FOUND,
            detail="Not found",
        )
        assert report.retried is False
        assert report.rejected is False
        assert report.retry_count == 0
        assert report.terminal is False
