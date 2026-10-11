"""Use Case: Create (or update) a vocabulary word.

application/use_cases/vocabulary/create_word_uc.py
──────────────────────────────────────────────────
If the user already has a word with the same text in the same source
language, the existing entry is updated with the newest metadata instead of
duplicating the row (matches the frontend "save word" flow).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from application.dto.vocabulary_dto import SrsStateDTO, VocabularyWordDTO
from application.ports.repositories.vocabulary_repo import VocabularyRepo
from application.use_cases.vocabulary.srs import DEFAULT_EASE_FACTOR
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

__all__ = ["CreateWordInput", "CreateWordUseCase"]


@dataclass(frozen=True, slots=True, kw_only=True)
class CreateWordInput:
    user_id: UserId
    word: str
    translation: str
    source_language: str = "ar"
    target_language: str = "en"
    book_id: int | None = None
    book_title: str | None = None
    sentence: str | None = None
    paragraph_index: int | None = None
    page: int | None = None
    anchor: dict | None = None
    chapter_title: str | None = None
    phonetic: str | None = None
    part_of_speech: str | None = None
    audio_urls: dict | None = None


class CreateWordUseCase:
    def __init__(self, vocab_repo: VocabularyRepo) -> None:
        self._repo = vocab_repo

    async def __call__(self, dto: CreateWordInput) -> Result[VocabularyWordDTO, AppError]:
        word_text = (dto.word or "").strip()
        translation = (dto.translation or "").strip()
        if not word_text or not translation:
            return Err(AppError.INVALID_INPUT)

        existing_result = await self._repo.find_word(dto.user_id, word_text, dto.source_language)
        if existing_result.is_err():
            return Err(existing_result.unwrap_err())

        existing = existing_result.unwrap()
        now = datetime.now(tz=UTC)

        if existing is not None:
            fields: dict = {
                "translation": translation,
                "target_language": dto.target_language,
                "updated_at": now,
            }
            optional_fields: dict = {
                "book_id": dto.book_id,
                "book_title": dto.book_title,
                "sentence": dto.sentence,
                "paragraph_index": dto.paragraph_index,
                "page": dto.page,
                "anchor": dto.anchor,
                "chapter_title": dto.chapter_title,
                "phonetic": dto.phonetic,
                "part_of_speech": dto.part_of_speech,
                "audio_urls": dto.audio_urls,
            }
            for key, value in optional_fields.items():
                if value is not None:
                    fields[key] = value
            updated_result = await self._repo.update_word(dto.user_id, existing.id, fields)
            if updated_result.is_err():
                return Err(updated_result.unwrap_err())
            updated = updated_result.unwrap()
            if updated is None:
                return Err(AppError.UNAVAILABLE)
            return Ok(updated)

        word_dto = VocabularyWordDTO(
            id=str(uuid.uuid4()),
            user_id=dto.user_id,
            word=word_text,
            translation=translation,
            source_language=dto.source_language,
            target_language=dto.target_language,
            book_id=dto.book_id,
            book_title=dto.book_title,
            sentence=dto.sentence,
            paragraph_index=dto.paragraph_index,
            page=dto.page,
            anchor=dto.anchor,
            chapter_title=dto.chapter_title,
            phonetic=dto.phonetic,
            part_of_speech=dto.part_of_speech,
            audio_urls=dto.audio_urls,
            status="new",
            difficulty=0.0,
            srs=SrsStateDTO(ease_factor=DEFAULT_EASE_FACTOR, interval=0, repetitions=0, next_review=now),
            created_at=now,
            updated_at=now,
        )
        return await self._repo.create_word(word_dto)
