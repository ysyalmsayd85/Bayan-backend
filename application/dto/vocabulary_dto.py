from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal, cast

from shared.ids import UserId

__all__ = [
    "SrsAnswer",
    "SrsStateDTO",
    "VocabularyReviewDTO",
    "VocabularyStatsDTO",
    "VocabularyWordDTO",
    "parse_srs_answer",
]

SrsAnswer = Literal["again", "hard", "good", "easy"]

_SRS_ANSWERS: frozenset[str] = frozenset({"again", "hard", "good", "easy"})


def parse_srs_answer(value: str | None) -> SrsAnswer | None:
    return cast(SrsAnswer, value) if value in _SRS_ANSWERS else None


@dataclass(frozen=True, slots=True, kw_only=True)
class SrsStateDTO:
    ease_factor: float = 2.5
    interval: int = 0
    repetitions: int = 0
    next_review: datetime
    last_review: datetime | None = None
    last_answer: SrsAnswer | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class VocabularyWordDTO:
    id: str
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
    status: str = "new"
    difficulty: float = 0.0
    srs: SrsStateDTO
    created_at: datetime
    updated_at: datetime
    review_count: int = 0
    correct_count: int = 0


@dataclass(frozen=True, slots=True, kw_only=True)
class VocabularyStatsDTO:
    total: int = 0
    new: int = 0
    learning: int = 0
    due: int = 0
    difficult: int = 0
    mastered: int = 0
    reviewed_today: int = 0
    streak: int = 0


@dataclass(frozen=True, slots=True, kw_only=True)
class VocabularyReviewDTO:
    """A single persisted review (audit trail row in vocabulary_reviews)."""

    id: str
    user_id: UserId
    word_id: str
    quality: SrsAnswer
    reviewed_at: datetime
