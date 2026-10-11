from __future__ import annotations

from typing import Protocol, runtime_checkable

from domain.entities.review import Review
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Result


@runtime_checkable
class ReviewRepo(Protocol):
    async def get_total_count(self) -> Result[int, AppError]: ...

    async def get_reviews_by_book(
        self,
        book_id: int,
        limit: int | None = None,
        offset: int = 0,
    ) -> Result[list[Review], AppError]: ...

    async def get_reviews_by_user(self, user_id: UserId) -> Result[list[Review], AppError]: ...

    async def get_review(self, review_id: str) -> Result[Review, AppError]: ...

    async def create_review(self, review: Review) -> Result[Review, AppError]: ...

    async def delete_review(self, review_id: str, user_id: UserId) -> Result[None, AppError]: ...

    async def get_average_rating(self, book_id: int) -> Result[float, AppError]: ...

    async def get_review_count(self, book_id: int) -> Result[int, AppError]: ...

    # ── Rating denormalization (Stage 5.8) ──────────────────────────────────
    # Reads and maintains the cached agg on the books table instead of
    # computing AVG(rating) inline on every book-detail query.

    async def get_book_rating_stats(self, book_id: int) -> Result[tuple[float, int], AppError]: ...

    async def increment_rating_stats(self, book_id: int, rating: int) -> Result[None, AppError]: ...

    async def decrement_rating_stats(self, book_id: int, rating: int) -> Result[None, AppError]: ...

    async def mark_helpful(self, review_id: str, user_id: UserId) -> Result[int, AppError]: ...

    async def has_user_reviewed(self, user_id: UserId, book_id: int) -> Result[bool, AppError]: ...
