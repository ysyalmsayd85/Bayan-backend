from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.review_repo import ReviewRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class DeleteReviewInput:
    review_id: str
    user_id: UserId


class DeleteReviewUseCase:
    def __init__(self, review_repo: ReviewRepo) -> None:
        self._review_repo = review_repo

    async def __call__(self, input_dto: DeleteReviewInput) -> Result[None, AppError]:
        result = await self._review_repo.get_review(input_dto.review_id)
        if result.is_err():
            return Err(result.unwrap_err())
        review = result.unwrap()
        if review.user_id != input_dto.user_id:
            return Err(AppError.FORBIDDEN)
        delete_result = await self._review_repo.delete_review(input_dto.review_id, input_dto.user_id)
        if delete_result.is_err():
            return Err(delete_result.unwrap_err())
        # Stage 5.8: keep the denormalized books aggregate in sync (atomic
        # decrement). A failure surfaces so the cached average never silently
        # drifts from the reviews table.
        stats_result = await self._review_repo.decrement_rating_stats(review.book_id, review.rating)
        if stats_result.is_err():
            return Err(stats_result.unwrap_err())
        return Ok(None)
