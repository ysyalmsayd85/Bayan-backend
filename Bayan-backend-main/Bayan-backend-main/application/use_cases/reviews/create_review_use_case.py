from __future__ import annotations

import uuid
from dataclasses import dataclass

from application.ports.repositories.review_repo import ReviewRepo
from domain.entities.review import Review
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class CreateReviewInput:
    user_id: UserId
    book_id: int
    rating: int
    text: str = ""


@dataclass(frozen=True)
class CreateReviewOutput:
    id: str
    book_id: int
    rating: int
    text: str = ""
    helpful_count: int = 0
    created_at: str = ""
    # Phase 5: echo the author back so the client can reconcile the optimistic
    # card it renders right after POST /reviews.
    user_id: str | None = None


class CreateReviewUseCase:
    def __init__(self, review_repo: ReviewRepo) -> None:
        self._review_repo = review_repo

    async def __call__(self, input_dto: CreateReviewInput) -> Result[CreateReviewOutput, AppError]:
        if input_dto.rating < 1 or input_dto.rating > 5:
            return Err(AppError.INVALID_INPUT)
        review = Review(
            id=uuid.uuid4().hex,
            user_id=input_dto.user_id,
            book_id=input_dto.book_id,
            rating=input_dto.rating,
            text=input_dto.text,
        )
        result = await self._review_repo.create_review(review)
        if result.is_err():
            return Err(result.unwrap_err())
        # Stage 5.8: keep the denormalized books aggregate in sync using a
        # single atomic UPDATE. A failure here is surfaced to the caller so
        # the cached average never silently drifts.
        stats_result = await self._review_repo.increment_rating_stats(review.book_id, review.rating)
        if stats_result.is_err():
            return Err(stats_result.unwrap_err())
        return Ok(
            CreateReviewOutput(
                id=review.id,
                book_id=review.book_id,
                rating=review.rating,
                text=review.text,
                helpful_count=review.helpful_count,
                created_at=review.created_at.isoformat(),
                user_id=str(review.user_id) if review.user_id is not None else None,
            )
        )
