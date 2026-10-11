from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class ReviewCreate(BaseModel):
    book_id: int
    rating: int = Field(..., ge=1, le=5)
    text: str = ""


class ReviewOut(BaseModel):
    id: str
    book_id: int
    user_id: str | None = None
    rating: int
    text: str = ""
    helpful_count: int = 0
    created_at: datetime | str | None = None


class ReviewListOut(BaseModel):
    reviews: list[ReviewOut] = []
    total: int = 0
    average_rating: float = 0.0


class ReviewHelpfulOut(BaseModel):
    helpful_count: int
