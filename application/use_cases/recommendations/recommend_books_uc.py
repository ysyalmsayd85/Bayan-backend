"""Recommend books for a user (F5).

application/use_cases/recommendations/recommend_books_uc.py
────────────────────────────────────────────────────────────

Orchestrates the recommendation engine through the ``RecommendationPort``
and decorates the raw ``Book`` entities with presentation metadata
(category name + card gradient) so the API layer is a pure passthrough.

The engine itself is swappable — swap the port implementation to replace
the hybrid heuristic with an ML model without touching this use case.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from application.dto.discover_dto import DiscoverBookItem
from application.ports.external.recommendation_port import RecommendationPort
from application.ports.repositories.category_repo import CategoryRepo
from application.services.discover_visuals import cover_color_for
from domain.entities.book import Book
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

__all__ = ["RecommendBooksInput", "RecommendBooksUseCase", "RecommendationsOutput"]

logger = logging.getLogger(__name__)

DEFAULT_LIMIT = 20
MAX_LIMIT = 50


@dataclass(frozen=True, slots=True)
class RecommendBooksInput:
    """Request payload for the recommendation use case."""

    user_id: UserId | None
    limit: int = DEFAULT_LIMIT


@dataclass(frozen=True, slots=True)
class RecommendationsOutput:
    """Decorated recommendation cards, most relevant first."""

    recommended: list[DiscoverBookItem] = field(default_factory=list)


class RecommendBooksUseCase:
    """Return personalised book recommendations for a reader."""

    def __init__(
        self,
        *,
        recommendation_port: RecommendationPort,
        category_repo: CategoryRepo,
    ) -> None:
        self._port = recommendation_port
        self._category_repo = category_repo

    async def __call__(
        self,
        input_dto: RecommendBooksInput,
    ) -> Result[RecommendationsOutput, AppError]:
        limit = max(1, min(input_dto.limit, MAX_LIMIT))

        result = await self._port.get_recommendations(input_dto.user_id, limit=limit)
        if result.is_err():
            return Err(result.unwrap_err())
        books = result.unwrap()

        category_name_map = await self._load_category_names()
        cards = [self._to_card(book, category_name_map) for book in books]
        return Ok(RecommendationsOutput(recommended=cards))

    async def _load_category_names(self) -> dict[int, str]:
        result = await self._category_repo.get_all()
        if result.is_err():
            logger.warning("[RecommendBooks] category names unavailable: %s", result.unwrap_err())
            return {}
        return {c.id: c.name for c in result.unwrap()}

    def _to_card(self, book: Book, category_name_map: dict[int, str]) -> DiscoverBookItem:
        cat_name = category_name_map.get(book.category_id, "") if book.category_id is not None else ""
        return DiscoverBookItem(
            id=book.id,
            title=book.title,
            author=book.author,
            category=cat_name,
            views=book.views,
            cover_color=cover_color_for(cat_name),
        )
