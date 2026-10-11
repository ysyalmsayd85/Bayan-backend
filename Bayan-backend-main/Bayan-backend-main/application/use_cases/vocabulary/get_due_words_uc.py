"""Use Case: Fetch words that are due for review."""

from __future__ import annotations

from dataclasses import dataclass, field

from application.dto.vocabulary_dto import VocabularyWordDTO
from application.ports.repositories.vocabulary_repo import VocabularyRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

__all__ = ["GetDueWordsInput", "GetDueWordsUseCase"]


@dataclass(frozen=True, slots=True, kw_only=True)
class GetDueWordsInput:
    user_id: UserId
    limit: int = 20


@dataclass(frozen=True, slots=True, kw_only=True)
class GetDueWordsOutput:
    words: list[VocabularyWordDTO] = field(default_factory=list)


class GetDueWordsUseCase:
    def __init__(self, vocab_repo: VocabularyRepo) -> None:
        self._repo = vocab_repo

    async def __call__(self, dto: GetDueWordsInput) -> Result[GetDueWordsOutput, AppError]:
        limit = max(1, min(dto.limit, 100))
        result = await self._repo.get_due_words(dto.user_id, limit=limit)
        if result.is_err():
            return Err(result.unwrap_err())
        return Ok(GetDueWordsOutput(words=result.unwrap()))
