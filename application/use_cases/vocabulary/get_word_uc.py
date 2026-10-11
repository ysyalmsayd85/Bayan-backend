"""Use Case: Fetch a single vocabulary word."""

from __future__ import annotations

from dataclasses import dataclass

from application.dto.vocabulary_dto import VocabularyWordDTO
from application.ports.repositories.vocabulary_repo import VocabularyRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

__all__ = ["GetWordInput", "GetWordUseCase"]


@dataclass(frozen=True, slots=True, kw_only=True)
class GetWordInput:
    user_id: UserId
    word_id: str


class GetWordUseCase:
    def __init__(self, vocab_repo: VocabularyRepo) -> None:
        self._repo = vocab_repo

    async def __call__(self, dto: GetWordInput) -> Result[VocabularyWordDTO, AppError]:
        result = await self._repo.get_word(dto.user_id, dto.word_id)
        if result.is_err():
            return Err(result.unwrap_err())
        word = result.unwrap()
        if word is None:
            return Err(AppError.NOT_FOUND)
        return Ok(word)
