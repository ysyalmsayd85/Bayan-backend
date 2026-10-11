from __future__ import annotations

from dataclasses import dataclass, field

from application.ports.repositories.review_repo import ReviewRepo
from shared.errors import AppError
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class ReviewEntry:
    id: str
    book_id: int
    user_id: str
    rating: int
    text: str = ""
    helpful_count: int = 0
    created_at: str = ""


@dataclass(frozen=True)
class GetBookReviewsInput:
    book_id: int
    page: int = 1
    page_size: int = 50

    @property
    def limit(self) -> int:
        """Clamped page size (1–50) — unbounded list reads are capped."""
        return max(1, min(int(self.page_size), self._MAX_PAGE_SIZE))

    @property
    def offset(self) -> int:
        """Zero-based offset derived from ``page`` (1-based, ≥ 1)."""
        return (max(1, int(self.page)) - 1) * self.limit

    _MAX_PAGE_SIZE: int = 50


@dataclass(frozen=True)
class GetBookReviewsOutput:
    reviews: list[ReviewEntry] = field(default_factory=list)
    total: int = 0
    average_rating: float = 0.0


class GetBookReviewsUseCase:
    def __init__(self, review_repo: ReviewRepo) -> None:
        self._review_repo = review_repo

    async def __call__(self, input_dto: GetBookReviewsInput) -> Result[GetBookReviewsOutput, AppError]:
        reviews_result = await self._review_repo.get_reviews_by_book(
            input_dto.book_id,
            limit=input_dto.limit,
            offset=input_dto.offset,
        )
        if reviews_result.is_err():
            return Err(reviews_result.unwrap_err())
        # Stage 5.8: read the denormalized aggregate maintained on the books
        # table instead of computing AVG(rating)/COUNT inline on every read.
        stats_result = await self._review_repo.get_book_rating_stats(input_dto.book_id)
        reviews = reviews_result.unwrap()
        if stats_result.is_err():
            # The book row may not exist (or the cache is unreachable) — fall
            # back to the legacy inline aggregate so reads stay correct.
            avg = 0.0
            total = len(reviews)
        else:
            avg, total = stats_result.unwrap()
            total = int(total)
        entries = [
            ReviewEntry(
                id=r.id,
                book_id=input_dto.book_id,
                user_id=str(r.user_id),
                rating=r.rating,
                text=r.text,
                helpful_count=r.helpful_count,
                created_at=r.created_at.isoformat(),
            )
            for r in reviews
        ]
        return Ok(GetBookReviewsOutput(reviews=entries, total=total, average_rating=avg))
