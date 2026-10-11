"""Recommendations API router (F5).

presentation/api/routers/recommendations_router.py
───────────────────────────────────────────────────

``GET /recommendations`` returns personalised book recommendations using the
hybrid content/popularity engine.  Anonymous callers receive a
popularity-based fallback.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends

from application.use_cases.recommendations.recommend_books_uc import (
    MAX_LIMIT,
    RecommendBooksInput,
    RecommendBooksUseCase,
)
from presentation.api.auth_deps import get_optional_user
from presentation.api.deps_core import get_recommend_books_uc, http_error
from presentation.api.schemas.discover_schema import CoverColorOut
from presentation.api.schemas.recommendation import RecommendationsOut, RecommendedBookOut
from shared.ids import UserId

logger = logging.getLogger("bayan.api.recommendations")

router = APIRouter(prefix="/recommendations", tags=["recommendations"])


@router.get("", response_model=RecommendationsOut)
async def recommendations(
    limit: int = 20,
    current_user: UserId | None = Depends(get_optional_user),
    uc: RecommendBooksUseCase = Depends(get_recommend_books_uc),
) -> RecommendationsOut:
    """Return book recommendations for the current reader."""
    result = await uc(
        RecommendBooksInput(
            user_id=current_user,
            limit=min(max(limit, 1), MAX_LIMIT),
        )
    )
    if result.is_err():
        logger.warning("[API] /recommendations failed: %s", result.unwrap_err())
        raise http_error(result.unwrap_err())

    cards = result.unwrap().recommended
    return RecommendationsOut(
        recommended=[
            RecommendedBookOut(
                id=int(c.id),
                title=c.title,
                author=c.author,
                category=c.category,
                views=c.views,
                cover_color=CoverColorOut(from_=c.cover_color.from_, to=c.cover_color.to),
            )
            for c in cards
        ]
    )
