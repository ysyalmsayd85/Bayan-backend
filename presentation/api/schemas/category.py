"""Pydantic schemas for the /categories endpoint (C3 — tree + counts).

presentation/api/schemas/category.py
──────────────────────────────────────
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class CategoryNodeOut(BaseModel):
    """A category node with its book count and nested children."""

    id: int
    name: str
    parent_id: int | None = None
    book_count: int = 0
    children: list[CategoryNodeOut] = Field(default_factory=list)
