from __future__ import annotations

from dataclasses import dataclass, field

from application.ports.repositories.review_repo import ReviewRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class UserReviewEntry:
    id: str
    book_id: int
    rating: int
    text: str = ""
    helpful_count: int = 0
    created_at: str = ""
    # Phase 5: the API has to return the author so the client can render the
    # "delete your own review" control. The row always carried user_id, but
    # dropping it here made every entry look anonymous, so ReviewOut.user_id
    # came back null and the frontend's isOwn check never matched.
    user_id: str | None = None


@dataclass(frozen=True)
class GetUserReviewsInput:
    user_id: UserId


@dataclass(frozen=True)
class GetUserReviewsOutput:
    reviews: list[UserReviewEntry] = field(default_factory=list)
    total: int = 0


class GetUserReviewsUseCase:
    def __init__(self, review_repo: ReviewRepo) -> None:
        self._review_repo = review_repo

    async def __call__(self, input_dto: GetUserReviewsInput) -> Result[GetUserReviewsOutput, AppError]:
        result = await self._review_repo.get_reviews_by_user(input_dto.user_id)
        if result.is_err():
            return Err(result.unwrap_err())
        reviews = result.unwrap()
        entries = [
            UserReviewEntry(
                id=r.id,
                book_id=r.book_id,
                rating=r.rating,
                text=r.text,
                helpful_count=r.helpful_count,
                created_at=r.created_at.isoformat(),
                user_id=str(r.user_id) if r.user_id is not None else None,
            )
            for r in reviews
        ]
        return Ok(GetUserReviewsOutput(reviews=entries, total=len(entries)))
