"""Response schemas for the /recommendations endpoint (F5).

presentation/api/schemas/recommendation.py
───────────────────────────────────────────
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from presentation.api.schemas.discover_schema import CoverColorOut


class RecommendedBookOut(BaseModel):
    """A single recommendation card, shaped like a discover-feed item."""

    id: int
    title: str
    author: str
    category: str = ""
    views: int = 0
    cover_color: CoverColorOut


class RecommendationsOut(BaseModel):
    """Payload returned by ``GET /recommendations``."""

    recommended: list[RecommendedBookOut] = Field(default_factory=list)
