from __future__ import annotations

from dataclasses import dataclass, field

from application.ports.repositories.reader_repo import ReaderRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class BookmarkEntry:
    id: str
    page: int
    label: str = ""
    created_at: str = ""


@dataclass(frozen=True)
class GetBookmarksInput:
    user_id: UserId
    book_id: int


@dataclass(frozen=True)
class GetBookmarksOutput:
    bookmarks: list[BookmarkEntry] = field(default_factory=list)
    total: int = 0


class GetBookmarksUseCase:
    def __init__(self, reader_repo: ReaderRepo) -> None:
        self._reader_repo = reader_repo

    async def __call__(self, input_dto: GetBookmarksInput) -> Result[GetBookmarksOutput, AppError]:
        result = await self._reader_repo.get_bookmarks(input_dto.user_id, input_dto.book_id)
        if result.is_err():
            return Err(result.unwrap_err())
        bookmarks = result.unwrap()
        entries = [
            BookmarkEntry(id=b.id, page=b.page, label=b.label, created_at=b.created_at.isoformat()) for b in bookmarks
        ]
        return Ok(GetBookmarksOutput(bookmarks=entries, total=len(entries)))
