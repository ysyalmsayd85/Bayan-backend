"""List authors with book counts (F3 — dedicated Author entity).

Returns a page of authors ordered by descending book count so the most
productive writers surface first.  An optional ``search`` string filters by
case-insensitive substring on the author name.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from application.ports.repositories.author_repo import AuthorRepo, AuthorWithCount
from shared.errors import AppError
from shared.pagination import Page
from shared.result import Err, Ok, Result

__all__ = [
    "AuthorSummary",
    "ListAuthorsInput",
    "ListAuthorsOutput",
    "ListAuthorsUseCase",
]


@dataclass(frozen=True)
class AuthorSummary:
    """A single author row paired with its live book count (read model)."""

    id: int
    name: str
    book_count: int = 0
    bio: str | None = None


@dataclass(frozen=True)
class ListAuthorsInput:
    """Request parameters for browsing the author catalogue."""

    search: str = ""
    page: Page = field(default_factory=Page.first)


@dataclass(frozen=True)
class ListAuthorsOutput:
    """A page of authors plus the full catalogue size."""

    items: list[AuthorSummary] = field(default_factory=list)
    total: int = 0
    page: Page = field(default_factory=Page.first)


class ListAuthorsUseCase:
    """Browse authors ordered by productivity (book count desc)."""

    def __init__(self, author_repo: AuthorRepo) -> None:
        self._author_repo = author_repo

    async def __call__(self, input_dto: ListAuthorsInput) -> Result[ListAuthorsOutput, AppError]:
        result = await self._author_repo.list_with_counts(
            page=input_dto.page,
            search=input_dto.search,
        )
        if result.is_err():
            return Err(result.unwrap_err())

        page_result = result.unwrap()
        items = [_to_summary(item) for item in page_result.items]
        return Ok(
            ListAuthorsOutput(
                items=items,
                total=page_result.total,
                page=input_dto.page,
            )
        )


def _to_summary(item: AuthorWithCount) -> AuthorSummary:
    return AuthorSummary(
        id=int(item.author.id),
        name=item.author.name,
        book_count=item.book_count,
        bio=item.author.bio,
    )
