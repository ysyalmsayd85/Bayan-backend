"""Use Case: Submit an SRS review answer for a word.

application/use_cases/vocabulary/submit_review_uc.py
────────────────────────────────────────────────────
Recomputes the SM-2 state on the server (``srs.calculate_srs_review``),
persists the updated SRS columns plus a ``vocabulary_reviews`` audit row,
and returns the same shape the frontend expects:
``{word_id, next_review, interval, ease_factor}``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from application.dto.vocabulary_dto import SrsAnswer
from application.ports.repositories.vocabulary_repo import VocabularyRepo
from application.use_cases.vocabulary.srs import calculate_srs_review, compute_status
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)

__all__ = ["SubmitReviewInput", "SubmitReviewOutput", "SubmitReviewUseCase"]

_QUALITY_TO_ANSWER: dict[int, SrsAnswer] = {
    5: "easy",
    4: "good",
    3: "good",
    2: "hard",
    1: "again",
    0: "again",
}

_CORRECT_ANSWERS: frozenset[SrsAnswer] = frozenset({"hard", "good", "easy"})


@dataclass(frozen=True, slots=True, kw_only=True)
class SubmitReviewInput:
    user_id: UserId
    word_id: str
    answer: SrsAnswer | None = None
    quality: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SubmitReviewOutput:
    word_id: str
    next_review: datetime
    interval: int
    ease_factor: float


class SubmitReviewUseCase:
    def __init__(self, vocab_repo: VocabularyRepo) -> None:
        self._repo = vocab_repo

    async def __call__(self, dto: SubmitReviewInput) -> Result[SubmitReviewOutput, AppError]:
        answer = self._resolve_answer(dto.answer, dto.quality)
        if answer is None:
            return Err(AppError.INVALID_INPUT)

        word_result = await self._repo.get_word(dto.user_id, dto.word_id)
        if word_result.is_err():
            return Err(word_result.unwrap_err())
        word = word_result.unwrap()
        if word is None:
            return Err(AppError.NOT_FOUND)

        now = datetime.now(tz=UTC)
        ease_factor, interval, repetitions, next_review = calculate_srs_review(
            ease_factor=word.srs.ease_factor,
            interval=word.srs.interval,
            repetitions=word.srs.repetitions,
            answer=answer,
            now=now,
        )
        new_status = compute_status(
            ease_factor=ease_factor,
            interval=interval,
            repetitions=repetitions,
            next_review=next_review,
            current_status=word.status,
            now=now,
        )
        is_correct = answer in _CORRECT_ANSWERS

        fields: dict = {
            "ease_factor": ease_factor,
            "interval": interval,
            "repetitions": repetitions,
            "next_review_at": next_review,
            "last_review_at": now,
            "last_answer": answer,
            "status": new_status,
            "review_count": word.review_count + 1,
            "correct_count": word.correct_count + (1 if is_correct else 0),
            "updated_at": now,
        }
        update_result = await self._repo.update_word(dto.user_id, dto.word_id, fields)
        if update_result.is_err():
            return Err(update_result.unwrap_err())
        if update_result.unwrap() is None:
            return Err(AppError.NOT_FOUND)

        review_result = await self._repo.add_review(
            user_id=dto.user_id,
            word_id=dto.word_id,
            quality=answer,
            reviewed_at=now,
        )
        if review_result.is_err():
            logger.warning(
                "[SubmitReviewUseCase] review trail write failed for word_id=%s: %s",
                dto.word_id,
                review_result.unwrap_err(),
            )

        return Ok(
            SubmitReviewOutput(
                word_id=dto.word_id,
                next_review=next_review,
                interval=interval,
                ease_factor=ease_factor,
            )
        )

    @staticmethod
    def _resolve_answer(answer: SrsAnswer | None, quality: int | None) -> SrsAnswer | None:
        if answer is not None:
            return answer
        if quality is not None:
            return _QUALITY_TO_ANSWER.get(quality)
        return None
