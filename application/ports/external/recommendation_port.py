"""Outbound Port — Recommendation Engine (F5).

application/ports/external/recommendation_port.py
──────────────────────────────────────────────────

Defines the *pure interface* that a recommendation backend must satisfy.
No SQL, no framework — only the contract.

The engine returns actual Book entities from the catalogue, scored by
relevance to the requesting user's profile (reading history, category
affinity, and global popularity signals).
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from domain.entities.book import Book
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Result

__all__ = ["RecommendationPort"]


@runtime_checkable
class RecommendationPort(Protocol):
    """Outbound port for personalised book recommendations.

    Implementations
    ───────────────
    ``infrastructure.adapters.book_recommendation_engine.BookRecommendationEngine``
        Content-based + popularity hybrid using reading history, category
        affinity, and trending scores.
    """

    async def get_recommendations(
        self,
        user_id: UserId | None,
        limit: int = 20,
    ) -> Result[list[Book], AppError]:
        """Return *limit* recommended books for *user_id*, ordered by relevance.

        Passing ``user_id=None`` requests a personalised feed attenuated to
        a pure popularity-based ("trending") fallback for anonymous callers.

        Returns
        -------
        ``Ok(list[Book])``
            Book entities that are best suited for this user.  An empty list
            is valid for a new user with no reading history and no trending
            catalogue.

        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
            - ``AppError.INTERNAL``    — unexpected, non-retryable failure.
        """
        ...
