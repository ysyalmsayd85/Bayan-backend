"""Use Case: Update a vocabulary word's editable fields (status/difficulty/srs/sentence)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from application.dto.vocabulary_dto import SrsStateDTO, VocabularyWordDTO
from application.ports.repositories.vocabulary_repo import VocabularyRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

__all__ = ["UpdateWordInput", "UpdateWordUseCase"]


@dataclass(frozen=True, slots=True, kw_only=True)
class UpdateWordInput:
    user_id: UserId
    word_id: str
    status: str | None = None
    difficulty: float | None = None
    sentence: str | None = None
    srs: SrsStateDTO | None = None


class UpdateWordUseCase:
    def __init__(self, vocab_repo: VocabularyRepo) -> None:
        self._repo = vocab_repo

    async def __call__(self, dto: UpdateWordInput) -> Result[VocabularyWordDTO, AppError]:
        word_result = await self._repo.get_word(dto.user_id, dto.word_id)
        if word_result.is_err():
            return Err(word_result.unwrap_err())
        word = word_result.unwrap()
        if word is None:
            return Err(AppError.NOT_FOUND)

        fields: dict = {"updated_at": datetime.now(tz=UTC)}
        if dto.status is not None:
            fields["status"] = dto.status
        if dto.difficulty is not None:
            fields["difficulty"] = dto.difficulty
        if dto.sentence is not None:
            fields["sentence"] = dto.sentence
        if dto.srs is not None:
            fields["ease_factor"] = dto.srs.ease_factor
            fields["interval"] = dto.srs.interval
            fields["repetitions"] = dto.srs.repetitions
            fields["next_review_at"] = dto.srs.next_review
            fields["last_review_at"] = dto.srs.last_review
            fields["last_answer"] = dto.srs.last_answer
            fields["status"] = dto.status or self._derive_status(dto.srs, word.status)

        if not any(k != "updated_at" for k in fields):
            return Ok(word)

        result = await self._repo.update_word(dto.user_id, dto.word_id, fields)
        if result.is_err():
            return Err(result.unwrap_err())
        updated = result.unwrap()
        if updated is None:
            return Err(AppError.NOT_FOUND)
        return Ok(updated)

    def _derive_status(self, srs: SrsStateDTO, current_status: str) -> str:
        from application.use_cases.vocabulary.srs import compute_status

        return compute_status(
            ease_factor=srs.ease_factor,
            interval=srs.interval,
            repetitions=srs.repetitions,
            next_review=srs.next_review,
            current_status=current_status,
        )
