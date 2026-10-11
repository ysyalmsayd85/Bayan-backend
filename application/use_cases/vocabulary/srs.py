"""SM-2 variant SRS algorithm for vocabulary review scheduling.

application/use_cases/vocabulary/srs.py
────────────────────────────────────────
Mirrors ``Bayan-frontend-main/lib/utils/srs.ts`` (``calculateSrsReview``,
``computeStatus``, ``isDueForReview``) so that the backend recomputes the
same scheduling state a client would have computed locally — e.g. submitting
an answer always advances ``next_review_at`` deterministically regardless of
the client's clock.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from application.dto.vocabulary_dto import SrsAnswer

__all__ = [
    "DEFAULT_EASE_FACTOR",
    "SRS_STATES",
    "calculate_srs_review",
    "compute_status",
    "is_due",
]

DEFAULT_EASE_FACTOR = 2.5
SRS_STATES = ("new", "learning", "due", "difficult", "mastered")

_MIN_EASE_FACTOR = 1.3


def calculate_srs_review(
    *,
    ease_factor: float,
    interval: int,
    repetitions: int,
    answer: SrsAnswer,
    now: datetime | None = None,
) -> tuple[float, int, int, datetime]:
    """Apply one review answer and return ``(ease_factor, interval, repetitions, next_review_at)``.

    Port of the frontend ``calculateSrsReview`` switch — interval and
    ease-factor math are byte-for-byte identical; ``next_review`` is produced
    server-side in UTC.
    """
    if answer == "again":
        repetitions = 0
        interval = 1
        ease_factor = max(_MIN_EASE_FACTOR, ease_factor - 0.2)
    elif answer == "hard":
        repetitions += 1
        interval = max(1, _ceil(interval * 1.2))
        ease_factor = max(_MIN_EASE_FACTOR, ease_factor - 0.15)
    elif answer == "good":
        repetitions += 1
        if repetitions == 1:
            interval = 1
        elif repetitions == 2:
            interval = 6
        else:
            interval = _ceil(interval * ease_factor)
    elif answer == "easy":
        repetitions += 1
        interval = 4 if repetitions == 1 else _ceil(interval * ease_factor * 1.3)
        ease_factor = ease_factor + 0.15
    else:  # pragma: no cover — guarded upstream by the schema Literal
        raise ValueError(f"Unknown SRS answer: {answer!r}")

    now = now or datetime.now(UTC)
    next_review = now + timedelta(days=interval)
    return ease_factor, interval, repetitions, next_review


def compute_status(
    *,
    ease_factor: float,
    interval: int,
    repetitions: int,
    next_review: datetime,
    current_status: str,
    now: datetime | None = None,
) -> str:
    """Derive the ``LearningStatus`` from SRS state — port of ``computeStatus``."""
    if current_status == "new" and repetitions == 0:
        return "new"
    if ease_factor < 1.8:
        return "difficult"
    if repetitions >= 5 and interval >= 30:
        return "mastered"
    now = now or datetime.now(UTC)
    if next_review.tzinfo is None:
        next_review = next_review.replace(tzinfo=UTC)
    if next_review.timestamp() <= now.timestamp():
        return "due"
    return "learning"


def is_due(next_review: datetime, now: datetime | None = None) -> bool:
    """Port of ``isDueForReview`` — due when the review time has arrived."""
    now = now or datetime.now(UTC)
    if next_review.tzinfo is None:
        next_review = next_review.replace(tzinfo=UTC)
    return next_review.timestamp() <= now.timestamp()


def _ceil(value: float) -> int:
    """Ceiling for interval math (mirrors ``Math.ceil`` in JS)."""
    from math import ceil

    return ceil(value)
