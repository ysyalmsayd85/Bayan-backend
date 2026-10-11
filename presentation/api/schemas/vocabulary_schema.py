"""Request/response schemas for the vocabulary / SRS API (Stage 2.1).

Serialisation follows the frontend integration contract
(``Bayan-frontend-main/lib/api/vocabulary.ts`` / ``lib/types/vocabulary.ts``):
snake_case fields with a nested ``srs`` object, plus ``reviewedToday`` in the
stats payload (the frontend reads it verbatim — no client-side remapping).
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

__all__ = [
    "ImportIn",
    "ImportItemIn",
    "ImportOut",
    "ReviewIn",
    "ReviewOut",
    "SrsOut",
    "VocabularyDeleteOut",
    "VocabularyListOut",
    "VocabularyStatsOut",
    "VocabularyWordIn",
    "VocabularyWordOut",
    "VocabularyWordPatchIn",
]

SRS_ANSWER = ("again", "hard", "good", "easy")
STATUS_VALUES = ("new", "learning", "due", "difficult", "mastered")


class SrsOut(BaseModel):
    ease_factor: float
    interval: int
    repetitions: int
    next_review: datetime
    last_review: datetime | None = None
    last_answer: str | None = None


class VocabularyWordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    word: str
    translation: str
    source_language: str
    target_language: str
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
    status: str
    difficulty: float
    srs: SrsOut
    created_at: datetime
    updated_at: datetime
    review_count: int
    correct_count: int


class VocabularyStatsOut(BaseModel):
    total: int = 0
    new: int = 0
    learning: int = 0
    due: int = 0
    difficult: int = 0
    mastered: int = 0
    reviewed_today: int = 0
    reviewedToday: int = 0  # noqa: N815 — FE contract field, read verbatim
    streak: int = 0


class VocabularyWordIn(BaseModel):
    word: str = Field(..., min_length=1, max_length=200)
    translation: str = Field(..., min_length=1)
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


class SrsPatch(BaseModel):
    ease_factor: float | None = None
    interval: int | None = None
    repetitions: int | None = None
    next_review: datetime | None = None
    last_review: datetime | None = None
    last_answer: str | None = None


class VocabularyWordPatchIn(BaseModel):
    status: str | None = None
    difficulty: float | None = None
    sentence: str | None = None
    srs: SrsPatch | None = None


class VocabularyListOut(BaseModel):
    words: list[VocabularyWordOut] = Field(default_factory=list)
    total: int = 0
    stats: VocabularyStatsOut = Field(default_factory=VocabularyStatsOut)


class ReviewIn(BaseModel):
    word_id: str
    answer: str | None = None
    quality: int | None = None


class ReviewOut(BaseModel):
    word_id: str
    next_review: datetime
    interval: int
    ease_factor: float


class ImportItemIn(BaseModel):
    word: str = Field(..., min_length=1, max_length=200)
    translation: str = Field(..., min_length=1)
    source_language: str = "ar"
    target_language: str = "en"
    sentence: str | None = None
    phonetic: str | None = None
    part_of_speech: str | None = None


class ImportIn(BaseModel):
    items: list[ImportItemIn] = Field(..., min_length=1, max_length=500)


class ImportOut(BaseModel):
    imported_count: int = 0


class VocabularyDeleteOut(BaseModel):
    deleted_count: int = 0
