"""Author detail — an author plus a page of their books (F3).

Fetches the ``Author`` aggregate by id, counts its books, and returns the
author's works ordered by popularity (views desc).  A missing author maps
to ``AppError.NOT_FOUND``.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from application.ports.repositories.author_repo import AuthorRepo
from application.ports.repositories.book_repo import BookRepo
from shared.errors import AppError
from shared.ids import AuthorId
from shared.pagination import Page
from shared.result import Err, Ok, Result

__all__ = [
    "AuthorBookEntry",
    "GetAuthorInput",
    "GetAuthorOutput",
    "GetAuthorUseCase",
]


@dataclass(frozen=True)
class AuthorBookEntry:
    """A book authored by the requested author (read model)."""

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


@dataclass(frozen=True)
class GetAuthorInput:
    """Request parameters for reading a single author."""

    author_id: AuthorId
    page: Page = field(default_factory=Page.first)


@dataclass(frozen=True)
class GetAuthorOutput:
    """The requested author, their book count, and a page of their books."""

    author_id: int
    name: str
    bio: str | None = None
    book_count: int = 0
    books: list[AuthorBookEntry] = field(default_factory=list)
    total_books: int = 0
    page: Page = field(default_factory=Page.first)


class GetAuthorUseCase:
    """Fetch a single author and a page of their books."""

    def __init__(self, author_repo: AuthorRepo, book_repo: BookRepo) -> None:
        self._author_repo = author_repo
        self._book_repo = book_repo

    async def __call__(self, input_dto: GetAuthorInput) -> Result[GetAuthorOutput, AppError]:
        author_result = await self._author_repo.get_by_id(input_dto.author_id)
        if author_result.is_err():
            return Err(author_result.unwrap_err())
        author = author_result.unwrap()

        count_result = await self._author_repo.count_books(input_dto.author_id)
        book_count = count_result.unwrap_or(0) if count_result.is_ok() else 0

        books_result = await self._book_repo.get_books_by_author(
            int(input_dto.author_id),
            input_dto.page,
        )
        books = []
        total_books = 0
        if books_result.is_ok():
            page_result = books_result.unwrap()
            total_books = page_result.total
            books = [
                AuthorBookEntry(
                    id=int(b.id),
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
                for b in page_result.items
            ]

        return Ok(
            GetAuthorOutput(
                author_id=int(author.id),
                name=author.name,
                bio=author.bio,
                book_count=book_count,
                books=books,
                total_books=total_books,
                page=input_dto.page,
            )
        )
