"""Use Case: Bulk-import vocabulary words.

application/use_cases/vocabulary/import_words_uc.py
───────────────────────────────────────────────────
Accepts a batch of word definitions and creates every row not already
present for this user (deduped case-insensitively on ``word`` +
``source_language``).  Returns the number of rows actually inserted.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from application.dto.vocabulary_dto import SrsStateDTO, VocabularyWordDTO
from application.ports.repositories.vocabulary_repo import VocabularyRepo
from application.use_cases.vocabulary.srs import DEFAULT_EASE_FACTOR
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

__all__ = ["ImportWordsInput", "ImportWordsOutput", "ImportWordsUseCase"]


@dataclass(frozen=True, slots=True, kw_only=True)
class ImportWordItem:
    word: str
    translation: str
    source_language: str = "ar"
    target_language: str = "en"
    sentence: str | None = None
    phonetic: str | None = None
    part_of_speech: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ImportWordsInput:
    user_id: UserId
    items: list[ImportWordItem] = field(default_factory=list)


@dataclass(frozen=True, slots=True, kw_only=True)
class ImportWordsOutput:
    imported_count: int = 0


class ImportWordsUseCase:
    def __init__(self, vocab_repo: VocabularyRepo) -> None:
        self._repo = vocab_repo

    async def __call__(self, dto: ImportWordsInput) -> Result[ImportWordsOutput, AppError]:
        if not dto.items:
            return Err(AppError.INVALID_INPUT)

        now = datetime.now(tz=UTC)
        words: list[VocabularyWordDTO] = []
        for item in dto.items:
            text = (item.word or "").strip()
            translation = (item.translation or "").strip()
            if not text or not translation:
                continue
            words.append(
                VocabularyWordDTO(
                    id=str(uuid.uuid4()),
                    user_id=dto.user_id,
                    word=text,
                    translation=translation,
                    source_language=item.source_language,
                    target_language=item.target_language,
                    sentence=item.sentence,
                    phonetic=item.phonetic,
                    part_of_speech=item.part_of_speech,
                    status="new",
                    difficulty=0.0,
                    srs=SrsStateDTO(ease_factor=DEFAULT_EASE_FACTOR, interval=0, repetitions=0, next_review=now),
                    created_at=now,
                    updated_at=now,
                )
            )

        if not words:
            return Ok(ImportWordsOutput(imported_count=0))

        result = await self._repo.import_words(dto.user_id, words)
        if result.is_err():
            return Err(result.unwrap_err())
        return Ok(ImportWordsOutput(imported_count=result.unwrap()))
