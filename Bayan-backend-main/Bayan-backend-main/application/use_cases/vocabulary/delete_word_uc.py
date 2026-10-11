"""Use Case: Delete a vocabulary word (and its review trail via FK cascade)."""

from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.vocabulary_repo import VocabularyRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

__all__ = ["DeleteWordInput", "DeleteWordUseCase"]


@dataclass(frozen=True, slots=True, kw_only=True)
class DeleteWordInput:
    user_id: UserId
    word_id: str


class DeleteWordUseCase:
    def __init__(self, vocab_repo: VocabularyRepo) -> None:
        self._repo = vocab_repo

    async def __call__(self, dto: DeleteWordInput) -> Result[int, AppError]:
        result = await self._repo.delete_word(dto.user_id, dto.word_id)
        if result.is_err():
            return Err(result.unwrap_err())
        return Ok(result.unwrap())
