"""Authors API router — list & detail (F3 — dedicated Author entity).

presentation/api/routers/authors_router.py
────────────────────────────────────────────────────────────

Public, read-only endpoints over the normalized ``authors`` table:

- ``GET /authors``                — browse authors (book_count desc)
- ``GET /authors/{author_id}``    — one author + a page of their books
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Query

from application.use_cases.authors.get_author_uc import GetAuthorInput, GetAuthorUseCase
from application.use_cases.authors.list_authors_uc import ListAuthorsInput, ListAuthorsUseCase
from presentation.api.dependencies import get_get_author_uc, get_list_authors_uc, http_error
from presentation.api.schemas.author import (
    AuthorBookOut,
    AuthorDetailOut,
    AuthorsOut,
    AuthorSummaryOut,
)
from shared.ids import mk_author_id
from shared.pagination import Page

logger = logging.getLogger("bayan.api.authors")

router = APIRouter(prefix="/authors", tags=["authors"])

_MAX_LIMIT = 100


@router.get("", response_model=AuthorsOut)
async def list_authors(
    search: str = Query(default="", max_length=120),
    limit: int = Query(default=25, ge=1, le=_MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    uc: ListAuthorsUseCase = Depends(get_list_authors_uc),
) -> AuthorsOut:
    """List authors ordered by book count (desc), optionally filtered by name."""
    page = Page(limit=limit, offset=offset)
    result = await uc(ListAuthorsInput(search=search, page=page))
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return AuthorsOut(
        items=[
            AuthorSummaryOut(
                id=item.id,
                name=item.name,
                biography=item.bio,
                book_count=item.book_count,
            )
            for item in output.items
        ],
        total=output.total,
        page=page.page_number,
        limit=page.limit,
        has_next=page.offset + page.limit < output.total,
    )


@router.get("/{author_id}", response_model=AuthorDetailOut)
async def get_author(
    author_id: int,
    limit: int = Query(default=25, ge=1, le=_MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    uc: GetAuthorUseCase = Depends(get_get_author_uc),
) -> AuthorDetailOut:
    """Return one author plus a page of their books (views desc)."""
    page = Page(limit=limit, offset=offset)
    result = await uc(GetAuthorInput(author_id=mk_author_id(author_id), page=page))
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return AuthorDetailOut(
        id=output.author_id,
        name=output.name,
        biography=output.bio,
        book_count=output.book_count,
        books=[
            AuthorBookOut(
                id=b.id,
                title=b.title,
                author=b.author,
                description=b.description,
                tags=b.tags,
                category_id=b.category_id,
                cover_url=b.cover_url,
                file_url=b.file_url,
                views=b.views,
                downloads=b.downloads,
                pub_year=b.pub_year,
            )
            for b in output.books
        ],
        total_books=output.total_books,
        page=page.page_number,
        limit=page.limit,
        has_next=page.offset + page.limit < output.total_books,
    )
