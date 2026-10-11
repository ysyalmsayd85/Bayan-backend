"""Pydantic response schemas for the /authors endpoints (F3).

presentation/api/schemas/author.py
──────────────────────────────────
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class AuthorBookOut(BaseModel):
    id: int
    title: str
    author: str = ""
    description: str = ""
    tags: str = ""
    category_id: int | None = None
    cover_url: str | None = None
    file_url: str | None = None
    views: int = 0
    downloads: int = 0
    pub_year: int | None = None


class AuthorSummaryOut(BaseModel):
    id: int
    name: str
    biography: str | None = None
    book_count: int = 0


class AuthorsOut(BaseModel):
    items: list[AuthorSummaryOut] = Field(default_factory=list)
    total: int = 0
    page: int = 1
    limit: int = 25
    has_next: bool = False


class AuthorDetailOut(AuthorSummaryOut):
    books: list[AuthorBookOut] = Field(default_factory=list)
    total_books: int = 0
    page: int = 1
    limit: int = 25
    has_next: bool = False
