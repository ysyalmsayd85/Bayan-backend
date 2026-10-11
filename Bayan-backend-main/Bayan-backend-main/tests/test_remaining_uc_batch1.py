# mypy: ignore-errors
"""Tests for library, notifications, reviews, compliance use cases.

tests/test_remaining_uc_batch1.py
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from application.use_cases.compliance.list_my_submissions_uc import (
    ListMySubmissionsInput,
    ListMySubmissionsOutput,
    ListMySubmissionsUseCase,
)
from application.use_cases.compliance.submit_book_uc import (
    SubmitBookInput,
    SubmitBookOutput,
    SubmitBookUseCase,
)
from application.use_cases.library.create_collection_use_case import (
    CreateCollectionInput,
    CreateCollectionOutput,
    CreateCollectionUseCase,
)
from application.use_cases.library.get_recently_viewed_use_case import (
    GetRecentlyViewedInput,
    GetRecentlyViewedOutput,
    GetRecentlyViewedUseCase,
    RecentlyViewedEntry,
)
from application.use_cases.library.get_saved_books_use_case import (
    GetSavedBooksInput,
    GetSavedBooksOutput,
    GetSavedBooksUseCase,
    SavedBookEntry,
)
from application.use_cases.notifications.list_notifications_uc import (
    ListNotificationsInput,
    ListNotificationsOutput,
    ListNotificationsUseCase,
    NotificationItem,
)
from application.use_cases.reviews.create_review_use_case import (
    CreateReviewInput,
    CreateReviewOutput,
    CreateReviewUseCase,
)
from application.use_cases.reviews.get_book_reviews_use_case import (
    GetBookReviewsInput,
    GetBookReviewsOutput,
    GetBookReviewsUseCase,
    ReviewEntry,
)
from application.use_cases.reviews.get_user_reviews_use_case import (
    GetUserReviewsInput,
    GetUserReviewsOutput,
    GetUserReviewsUseCase,
    UserReviewEntry,
)
from shared.errors import AppError
from shared.ids import BookId, UserId
from shared.result import Err, Ok

pytestmark = pytest.mark.asyncio

USER_ID = UserId("user-1")
OTHER_USER_ID = UserId("user-2")
NOW = datetime(2025, 6, 1, 12, 0, 0, tzinfo=UTC)


# ══════════════════════════════════════════════════════════════════════════════
# GetSavedBooksUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestGetSavedBooksUseCase:
    @pytest.fixture
    def use_case(self) -> GetSavedBooksUseCase:
        uc = GetSavedBooksUseCase(
            library_repo=AsyncMock(),
            book_repo=AsyncMock(),
            reader_repo=AsyncMock(),
            offline_repo=AsyncMock(),
        )
        uc._offline_repo.list_active = AsyncMock(return_value=Ok([]))
        uc._reader_repo.get_reading_progress = AsyncMock(return_value=Ok(None))
        return uc

    async def test_success_with_books(self, use_case: GetSavedBooksUseCase) -> None:
        saved = [
            SimpleNamespace(book_id="1", saved_at=NOW),
            SimpleNamespace(book_id="2", saved_at=NOW),
        ]
        use_case._library_repo.get_saved_books = AsyncMock(return_value=Ok(saved))

        book_map = {
            "1": SimpleNamespace(
                title="Book A",
                author="Author A",
                category_id=1,
                views=10,
                downloads=5,
                has_file=True,
                added_at=NOW,
            ),
            "2": SimpleNamespace(
                title="Book B",
                author="Author B",
                category_id=2,
                views=20,
                downloads=8,
                has_file=False,
                added_at=NOW,
            ),
        }
        use_case._book_repo.get_by_ids = AsyncMock(return_value=Ok(book_map))

        result = await use_case(GetSavedBooksInput(user_id=USER_ID))

        assert isinstance(result, Ok)
        output = result.unwrap()
        assert isinstance(output, GetSavedBooksOutput)
        assert len(output.books) == 2
        assert output.total == 2
        assert output.books[0].book_id == "1"
        assert output.books[0].title == "Book A"
        assert output.books[1].book_id == "2"
        assert output.books[1].title == "Book B"

    async def test_empty_list(self, use_case: GetSavedBooksUseCase) -> None:
        use_case._library_repo.get_saved_books = AsyncMock(return_value=Ok([]))
        result = await use_case(GetSavedBooksInput(user_id=USER_ID))
        assert isinstance(result, Ok)
        output = result.unwrap()
        assert output.books == []
        assert output.total == 0

    async def test_repo_error(self, use_case: GetSavedBooksUseCase) -> None:
        use_case._library_repo.get_saved_books = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(GetSavedBooksInput(user_id=USER_ID))
        assert isinstance(result, Err)
        assert result.error is AppError.UNAVAILABLE


# ══════════════════════════════════════════════════════════════════════════════
# GetRecentlyViewedUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestGetRecentlyViewedUseCase:
    @pytest.fixture
    def use_case(self) -> GetRecentlyViewedUseCase:
        return GetRecentlyViewedUseCase(library_repo=AsyncMock(), book_repo=AsyncMock())

    async def test_success_with_items(self, use_case: GetRecentlyViewedUseCase) -> None:
        viewed = [SimpleNamespace(book_id="1", viewed_at=NOW)]
        use_case._library_repo.get_recently_viewed = AsyncMock(return_value=Ok(viewed))

        book_map = {
            "1": SimpleNamespace(
                title="Book A",
                author="Author A",
                category_id=1,
                views=10,
                downloads=5,
                has_file=True,
                added_at=NOW,
            ),
        }
        use_case._book_repo.get_by_ids = AsyncMock(return_value=Ok(book_map))

        result = await use_case(GetRecentlyViewedInput(user_id=USER_ID))

        assert isinstance(result, Ok)
        output = result.unwrap()
        assert isinstance(output, GetRecentlyViewedOutput)
        assert len(output.books) == 1
        assert output.books[0].book_id == "1"
        assert output.books[0].title == "Book A"

    async def test_empty_list(self, use_case: GetRecentlyViewedUseCase) -> None:
        use_case._library_repo.get_recently_viewed = AsyncMock(return_value=Ok([]))
        result = await use_case(GetRecentlyViewedInput(user_id=USER_ID))
        assert isinstance(result, Ok)
        assert result.unwrap().books == []

    async def test_repo_error(self, use_case: GetRecentlyViewedUseCase) -> None:
        use_case._library_repo.get_recently_viewed = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(GetRecentlyViewedInput(user_id=USER_ID))
        assert isinstance(result, Err)
        assert result.error is AppError.UNAVAILABLE


# ══════════════════════════════════════════════════════════════════════════════
# CreateCollectionUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestCreateCollectionUseCase:
    @pytest.fixture
    def use_case(self) -> CreateCollectionUseCase:
        return CreateCollectionUseCase(library_repo=AsyncMock())

    async def test_success(self, use_case: CreateCollectionUseCase) -> None:
        use_case._library_repo.create_collection = AsyncMock(return_value=Ok(None))

        result = await use_case(
            CreateCollectionInput(
                user_id=USER_ID,
                name="My Collection",
                description="A test collection",
            )
        )

        assert isinstance(result, Ok)
        output = result.unwrap()
        assert isinstance(output, CreateCollectionOutput)
        assert output.name == "My Collection"
        assert output.description == "A test collection"
        assert output.book_count == 0
        use_case._library_repo.create_collection.assert_awaited_once()

    async def test_repo_error(self, use_case: CreateCollectionUseCase) -> None:
        use_case._library_repo.create_collection = AsyncMock(return_value=Err(AppError.INTERNAL))

        result = await use_case(
            CreateCollectionInput(
                user_id=USER_ID,
                name="Fail Collection",
            )
        )

        assert isinstance(result, Err)
        assert result.error is AppError.INTERNAL


# ══════════════════════════════════════════════════════════════════════════════
# ListNotificationsUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestListNotificationsUseCase:
    @pytest.fixture
    def use_case(self) -> ListNotificationsUseCase:
        return ListNotificationsUseCase(notification_repo=AsyncMock())

    async def test_success_with_notifications(self, use_case: ListNotificationsUseCase) -> None:
        raw = [
            SimpleNamespace(
                id="n1", type="info", title="Hello", body="Body", is_read=False, payload=None, created_at=NOW
            ),
        ]
        use_case._notification_repo.list_by_user = AsyncMock(return_value=Ok(raw))
        use_case._notification_repo.count_by_user = AsyncMock(return_value=Ok(10))
        use_case._notification_repo.unread_count = AsyncMock(return_value=Ok(3))

        result = await use_case(ListNotificationsInput(user_id=USER_ID))

        assert isinstance(result, Ok)
        output = result.unwrap()
        assert isinstance(output, ListNotificationsOutput)
        assert len(output.notifications) == 1
        assert output.notifications[0].id == "n1"
        assert output.notifications[0].type == "info"
        assert output.total == 10
        assert output.unread == 3

    async def test_empty(self, use_case: ListNotificationsUseCase) -> None:
        use_case._notification_repo.list_by_user = AsyncMock(return_value=Ok([]))
        use_case._notification_repo.count_by_user = AsyncMock(return_value=Ok(0))
        use_case._notification_repo.unread_count = AsyncMock(return_value=Ok(0))

        result = await use_case(ListNotificationsInput(user_id=USER_ID))

        assert isinstance(result, Ok)
        output = result.unwrap()
        assert output.notifications == []
        assert output.total == 0
        assert output.unread == 0

    async def test_repo_error_on_list(self, use_case: ListNotificationsUseCase) -> None:
        use_case._notification_repo.list_by_user = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(ListNotificationsInput(user_id=USER_ID))
        assert isinstance(result, Err)
        assert result.error is AppError.UNAVAILABLE


# ══════════════════════════════════════════════════════════════════════════════
# CreateReviewUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestCreateReviewUseCase:
    @pytest.fixture
    def use_case(self) -> CreateReviewUseCase:
        return CreateReviewUseCase(review_repo=AsyncMock())

    async def test_success(self, use_case: CreateReviewUseCase) -> None:
        use_case._review_repo.create_review = AsyncMock(return_value=Ok(None))
        # Stage 5.8: denormalized books aggregate must be incremented.
        use_case._review_repo.increment_rating_stats = AsyncMock(return_value=Ok(None))

        result = await use_case(
            CreateReviewInput(
                user_id=USER_ID,
                book_id="book-42",
                rating=5,
                text="Great!",
            )
        )

        assert isinstance(result, Ok)
        output = result.unwrap()
        assert isinstance(output, CreateReviewOutput)
        assert output.book_id == "book-42"
        assert output.rating == 5
        assert output.text == "Great!"
        use_case._review_repo.create_review.assert_awaited_once()
        use_case._review_repo.increment_rating_stats.assert_awaited_once_with("book-42", 5)

    async def test_invalid_rating_below_one(self, use_case: CreateReviewUseCase) -> None:
        result = await use_case(
            CreateReviewInput(
                user_id=USER_ID,
                book_id="book-42",
                rating=0,
            )
        )
        assert isinstance(result, Err)
        assert result.error is AppError.INVALID_INPUT
        use_case._review_repo.create_review.assert_not_called()

    async def test_invalid_rating_above_five(self, use_case: CreateReviewUseCase) -> None:
        result = await use_case(
            CreateReviewInput(
                user_id=USER_ID,
                book_id="book-42",
                rating=6,
            )
        )
        assert isinstance(result, Err)
        assert result.error is AppError.INVALID_INPUT

    async def test_repo_error(self, use_case: CreateReviewUseCase) -> None:
        use_case._review_repo.create_review = AsyncMock(return_value=Err(AppError.INTERNAL))

        result = await use_case(
            CreateReviewInput(
                user_id=USER_ID,
                book_id="book-42",
                rating=3,
            )
        )
        assert isinstance(result, Err)
        assert result.error is AppError.INTERNAL


# ══════════════════════════════════════════════════════════════════════════════
# GetUserReviewsUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestGetUserReviewsUseCase:
    @pytest.fixture
    def use_case(self) -> GetUserReviewsUseCase:
        return GetUserReviewsUseCase(review_repo=AsyncMock())

    async def test_success_with_reviews(self, use_case: GetUserReviewsUseCase) -> None:
        raw = [
            SimpleNamespace(
                id="r1",
                book_id="b1",
                rating=4,
                text="Nice",
                helpful_count=2,
                created_at=NOW,
                user_id=USER_ID,
            ),
            SimpleNamespace(
                id="r2",
                book_id="b2",
                rating=5,
                text="Great",
                helpful_count=3,
                created_at=NOW,
                user_id=OTHER_USER_ID,
            ),
        ]
        use_case._review_repo.get_reviews_by_user = AsyncMock(return_value=Ok(raw))

        result = await use_case(GetUserReviewsInput(user_id=USER_ID))

        assert isinstance(result, Ok)
        output = result.unwrap()
        assert isinstance(output, GetUserReviewsOutput)
        assert len(output.reviews) == 2
        assert output.total == 2
        assert output.reviews[0].id == "r1"
        assert output.reviews[1].id == "r2"
        # Phase 5: the author must survive the mapping or the client can never
        # tell which reviews are the caller's own.
        assert output.reviews[0].user_id == USER_ID
        assert output.reviews[1].user_id == OTHER_USER_ID

    async def test_empty(self, use_case: GetUserReviewsUseCase) -> None:
        use_case._review_repo.get_reviews_by_user = AsyncMock(return_value=Ok([]))
        result = await use_case(GetUserReviewsInput(user_id=USER_ID))
        assert isinstance(result, Ok)
        output = result.unwrap()
        assert output.reviews == []
        assert output.total == 0

    async def test_repo_error(self, use_case: GetUserReviewsUseCase) -> None:
        use_case._review_repo.get_reviews_by_user = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(GetUserReviewsInput(user_id=USER_ID))
        assert isinstance(result, Err)
        assert result.error is AppError.UNAVAILABLE


# ══════════════════════════════════════════════════════════════════════════════
# GetBookReviewsUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestGetBookReviewsUseCase:
    @pytest.fixture
    def use_case(self) -> GetBookReviewsUseCase:
        return GetBookReviewsUseCase(review_repo=AsyncMock())

    async def test_success_with_reviews(self, use_case: GetBookReviewsUseCase) -> None:
        raw = [
            SimpleNamespace(id="r1", user_id=UserId("u1"), rating=4, text="Good", helpful_count=1, created_at=NOW),
            SimpleNamespace(id="r2", user_id=UserId("u2"), rating=5, text="Excellent", helpful_count=2, created_at=NOW),
        ]
        use_case._review_repo.get_reviews_by_book = AsyncMock(return_value=Ok(raw))
        use_case._review_repo.get_book_rating_stats = AsyncMock(return_value=Ok((4.5, 2)))

        result = await use_case(GetBookReviewsInput(book_id="book-42"))

        assert isinstance(result, Ok)
        output = result.unwrap()
        assert isinstance(output, GetBookReviewsOutput)
        assert len(output.reviews) == 2
        assert output.total == 2
        assert output.average_rating == 4.5
        assert output.reviews[0].id == "r1"
        assert output.reviews[1].id == "r2"

    async def test_success_paginated(self, use_case: GetBookReviewsUseCase) -> None:
        raw = [
            SimpleNamespace(id="r1", user_id=UserId("u1"), rating=4, text="Good", helpful_count=1, created_at=NOW),
        ]
        use_case._review_repo.get_reviews_by_book = AsyncMock(return_value=Ok(raw))
        use_case._review_repo.get_book_rating_stats = AsyncMock(return_value=Ok((4.5, 7)))

        result = await use_case(GetBookReviewsInput(book_id="book-42", page=2, page_size=10))

        assert isinstance(result, Ok)
        output = result.unwrap()
        assert len(output.reviews) == 1
        assert output.total == 7
        input_dto = GetBookReviewsInput(book_id=1)
        assert input_dto.limit == 50
        assert input_dto.offset == 0
        assert GetBookReviewsInput(book_id=1, page=3, page_size=10).offset == 20
        assert GetBookReviewsInput(book_id=1, page_size=999).limit == 50

    async def test_empty(self, use_case: GetBookReviewsUseCase) -> None:
        use_case._review_repo.get_reviews_by_book = AsyncMock(return_value=Ok([]))
        use_case._review_repo.get_book_rating_stats = AsyncMock(return_value=Ok((0.0, 0)))

        result = await use_case(GetBookReviewsInput(book_id="book-42"))

        assert isinstance(result, Ok)
        output = result.unwrap()
        assert output.reviews == []
        assert output.total == 0
        assert output.average_rating == 0.0

    async def test_repo_error_on_reviews(self, use_case: GetBookReviewsUseCase) -> None:
        use_case._review_repo.get_reviews_by_book = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(GetBookReviewsInput(book_id="book-42"))
        assert isinstance(result, Err)
        assert result.error is AppError.UNAVAILABLE

    async def test_stats_error_falls_back_flat(self, use_case: GetBookReviewsUseCase) -> None:
        # Stage 5.8: a failed denormalized-stats read must not sink the whole
        # request — fall back to the current page so reviews stay visible.
        raw = [
            SimpleNamespace(id="r1", user_id=UserId("u1"), rating=4, text="Good", helpful_count=1, created_at=NOW),
        ]
        use_case._review_repo.get_reviews_by_book = AsyncMock(return_value=Ok(raw))
        use_case._review_repo.get_book_rating_stats = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(GetBookReviewsInput(book_id="book-42"))
        assert isinstance(result, Ok)
        output = result.unwrap()
        assert len(output.reviews) == 1
        assert output.total == 1
        assert output.average_rating == 0.0

    async def test_stats_error_empty_book(self, use_case: GetBookReviewsUseCase) -> None:
        use_case._review_repo.get_reviews_by_book = AsyncMock(return_value=Ok([]))
        use_case._review_repo.get_book_rating_stats = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(GetBookReviewsInput(book_id="book-42"))
        assert isinstance(result, Ok)
        output = result.unwrap()
        assert output.reviews == []
        assert output.total == 0
        assert output.average_rating == 0.0


# ══════════════════════════════════════════════════════════════════════════════
# SubmitBookUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestSubmitBookUseCase:
    @pytest.fixture
    def use_case(self) -> SubmitBookUseCase:
        return SubmitBookUseCase(self_pub_repo=AsyncMock())

    async def test_success(self, use_case: SubmitBookUseCase) -> None:
        submission = SimpleNamespace(
            id="sub-1",
            user_id=str(USER_ID),
            title="My Book",
            author="Me",
            description="A book",
            tags="fiction",
            category_id=1,
            file_url="https://example.com/book.pdf",
            file_size_mb=2.5,
            license_type="open",
            license_url="https://example.com/license",
            status="pending",
            reviewed_by=None,
            review_note="",
            book_id=None,
            created_at=NOW,
            reviewed_at=None,
        )
        use_case._repo.create = AsyncMock(return_value=Ok(submission))

        result = await use_case(
            SubmitBookInput(
                user_id=USER_ID,
                title="My Book",
                author="Me",
                description="A book",
                tags="fiction",
                category_id=1,
                file_url="https://example.com/book.pdf",
                file_size_mb=2.5,
                license_type="open",
                license_url="https://example.com/license",
            )
        )

        assert isinstance(result, Ok)
        output = result.unwrap()
        assert isinstance(output, SubmitBookOutput)
        assert output.submission.id == "sub-1"
        assert output.submission.title == "My Book"
        use_case._repo.create.assert_awaited_once()

    async def test_missing_title(self, use_case: SubmitBookUseCase) -> None:
        result = await use_case(
            SubmitBookInput(
                user_id=USER_ID,
                title="",
                author="Me",
                file_url="https://example.com/book.pdf",
                license_type="open",
            )
        )
        assert isinstance(result, Err)
        assert result.error is AppError.INVALID_INPUT

    async def test_missing_author(self, use_case: SubmitBookUseCase) -> None:
        result = await use_case(
            SubmitBookInput(
                user_id=USER_ID,
                title="My Book",
                author="",
                file_url="https://example.com/book.pdf",
                license_type="open",
            )
        )
        assert isinstance(result, Err)
        assert result.error is AppError.INVALID_INPUT

    async def test_missing_file_url(self, use_case: SubmitBookUseCase) -> None:
        result = await use_case(
            SubmitBookInput(
                user_id=USER_ID,
                title="My Book",
                author="Me",
                file_url="",
                license_type="open",
            )
        )
        assert isinstance(result, Err)
        assert result.error is AppError.INVALID_INPUT

    async def test_missing_license_type(self, use_case: SubmitBookUseCase) -> None:
        result = await use_case(
            SubmitBookInput(
                user_id=USER_ID,
                title="My Book",
                author="Me",
                file_url="https://example.com/book.pdf",
                license_type="",
            )
        )
        assert isinstance(result, Err)
        assert result.error is AppError.INVALID_INPUT

    async def test_repo_error(self, use_case: SubmitBookUseCase) -> None:
        use_case._repo.create = AsyncMock(return_value=Err(AppError.INTERNAL))
        result = await use_case(
            SubmitBookInput(
                user_id=USER_ID,
                title="My Book",
                author="Me",
                file_url="https://example.com/book.pdf",
                license_type="open",
            )
        )
        assert isinstance(result, Err)
        assert result.error is AppError.INTERNAL


# ══════════════════════════════════════════════════════════════════════════════
# ListMySubmissionsUseCase
# ══════════════════════════════════════════════════════════════════════════════


class TestListMySubmissionsUseCase:
    @pytest.fixture
    def use_case(self) -> ListMySubmissionsUseCase:
        return ListMySubmissionsUseCase(self_pub_repo=AsyncMock())

    async def test_success(self, use_case: ListMySubmissionsUseCase) -> None:
        submissions = [
            SimpleNamespace(id="s1", title="Book 1"),
            SimpleNamespace(id="s2", title="Book 2"),
        ]
        use_case._repo.list_by_user = AsyncMock(return_value=Ok(submissions))

        result = await use_case(
            ListMySubmissionsInput(
                user_id=USER_ID,
                limit=10,
                offset=0,
            )
        )

        assert isinstance(result, Ok)
        output = result.unwrap()
        assert isinstance(output, ListMySubmissionsOutput)
        assert len(output.submissions) == 2
        assert output.submissions[0].id == "s1"
        use_case._repo.list_by_user.assert_awaited_once_with(USER_ID, limit=10, offset=0)

    async def test_empty(self, use_case: ListMySubmissionsUseCase) -> None:
        use_case._repo.list_by_user = AsyncMock(return_value=Ok([]))
        result = await use_case(ListMySubmissionsInput(user_id=USER_ID))
        assert isinstance(result, Ok)
        assert result.unwrap().submissions == []

    async def test_repo_error(self, use_case: ListMySubmissionsUseCase) -> None:
        use_case._repo.list_by_user = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        result = await use_case(ListMySubmissionsInput(user_id=USER_ID))
        assert isinstance(result, Err)
        assert result.error is AppError.UNAVAILABLE
