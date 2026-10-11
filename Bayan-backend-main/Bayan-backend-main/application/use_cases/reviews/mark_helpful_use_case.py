from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.review_repo import ReviewRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class MarkHelpfulInput:
    review_id: str
    user_id: UserId


@dataclass(frozen=True)
class MarkHelpfulOutput:
    helpful_count: int


class MarkHelpfulUseCase:
    def __init__(self, review_repo: ReviewRepo) -> None:
        self._review_repo = review_repo

    async def __call__(self, input_dto: MarkHelpfulInput) -> Result[MarkHelpfulOutput, AppError]:
        result = await self._review_repo.mark_helpful(input_dto.review_id, input_dto.user_id)
        if result.is_err():
            return Err(result.unwrap_err())
        return Ok(MarkHelpfulOutput(helpful_count=result.unwrap()))
