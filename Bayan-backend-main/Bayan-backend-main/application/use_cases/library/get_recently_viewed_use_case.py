from __future__ import annotations

from dataclasses import dataclass, field

from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.library_repo import LibraryRepo
from shared.errors import AppError
from shared.ids import BookId, UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class RecentlyViewedEntry:
    book_id: int
    viewed_at: str = ""
    title: str = ""
    author: str = ""
    category_id: int | None = None
    category_name: str = ""
    views: int = 0
    downloads: int = 0
    has_file: bool = False
    added_at: str = ""


@dataclass(frozen=True)
class GetRecentlyViewedInput:
    user_id: UserId


@dataclass(frozen=True)
class GetRecentlyViewedOutput:
    books: list[RecentlyViewedEntry] = field(default_factory=list)


class GetRecentlyViewedUseCase:
    def __init__(
        self,
        library_repo: LibraryRepo,
        book_repo: BookRepo,
    ) -> None:
        self._library_repo = library_repo
        self._book_repo = book_repo

    async def __call__(self, input_dto: GetRecentlyViewedInput) -> Result[GetRecentlyViewedOutput, AppError]:
        viewed_result = await self._library_repo.get_recently_viewed(input_dto.user_id)
        if viewed_result.is_err():
            return Err(viewed_result.unwrap_err())
        viewed = viewed_result.unwrap()

        if not viewed:
            return Ok(GetRecentlyViewedOutput(books=[]))

        book_ids = [BookId(v.book_id) for v in viewed]
        books_result = await self._book_repo.get_by_ids(book_ids)
        if books_result.is_err():
            return Err(books_result.unwrap_err())
        books_map = books_result.unwrap()

        entries: list[RecentlyViewedEntry] = []
        for v in viewed:
            book = books_map.get(str(v.book_id))
            if book is None:
                continue
            entries.append(
                RecentlyViewedEntry(
                    book_id=v.book_id,
                    viewed_at=v.viewed_at.isoformat() if hasattr(v.viewed_at, "isoformat") else str(v.viewed_at),
                    title=book.title,
                    author=book.author,
                    category_id=book.category_id,
                    views=book.views,
                    downloads=book.downloads,
                    has_file=book.has_file,
                    added_at=book.added_at.isoformat() if hasattr(book.added_at, "isoformat") else str(book.added_at),
                )
            )

        return Ok(GetRecentlyViewedOutput(books=entries))
