from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import PurePosixPath

from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.library_repo import LibraryRepo
from application.ports.repositories.offline_repo import OfflineRepo
from application.ports.repositories.reader_repo import ReaderRepo
from shared.errors import AppError
from shared.ids import BookId, UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class SavedBookEntry:
    book_id: int
    saved_at: str
    title: str = ""
    author: str = ""
    category_id: int | None = None
    category_name: str = ""
    views: int = 0
    downloads: int = 0
    has_file: bool = False
    added_at: str = ""
    cover_url: str | None = None
    progress: float | None = None
    downloaded: bool = False
    file_size_mb: float | None = None
    content_format: str | None = None


@dataclass(frozen=True)
class GetSavedBooksInput:
    user_id: UserId


@dataclass(frozen=True)
class GetSavedBooksOutput:
    books: list[SavedBookEntry] = field(default_factory=list)
    total: int = 0


def _content_format_from_url(file_url: str | None) -> str | None:
    """Return the lower-cased file extension (e.g. ``epub``) or ``None``."""
    if not file_url:
        return None
    suffix = PurePosixPath(file_url.split("?", 1)[0]).suffix.lstrip(".").lower()
    return suffix or None


class GetSavedBooksUseCase:
    def __init__(
        self,
        library_repo: LibraryRepo,
        book_repo: BookRepo,
        reader_repo: ReaderRepo,
        offline_repo: OfflineRepo,
    ) -> None:
        self._library_repo = library_repo
        self._book_repo = book_repo
        self._reader_repo = reader_repo
        self._offline_repo = offline_repo

    async def __call__(self, input_dto: GetSavedBooksInput) -> Result[GetSavedBooksOutput, AppError]:
        saved_result = await self._library_repo.get_saved_books(input_dto.user_id)
        if saved_result.is_err():
            return Err(saved_result.unwrap_err())
        saved = saved_result.unwrap()

        if not saved:
            return Ok(GetSavedBooksOutput(books=[], total=0))

        book_ids = [BookId(s.book_id) for s in saved]
        books_result = await self._book_repo.get_by_ids(book_ids)
        if books_result.is_err():
            return Err(books_result.unwrap_err())
        books_map = books_result.unwrap()

        downloaded_ids: set[int] = set()
        offline_result = await self._offline_repo.list_active(input_dto.user_id)
        if offline_result.is_ok():
            downloaded_ids = {d.book_id for d in offline_result.unwrap() if d.is_active}

        entries: list[SavedBookEntry] = []
        for s in saved:
            book = books_map.get(str(s.book_id))
            if book is None:
                continue
            progress = None
            progress_result = await self._reader_repo.get_reading_progress(input_dto.user_id, s.book_id)
            if progress_result.is_ok():
                prog = progress_result.unwrap()
                if prog is not None:
                    progress = prog.percent
            entries.append(
                SavedBookEntry(
                    book_id=s.book_id,
                    saved_at=s.saved_at.isoformat() if hasattr(s.saved_at, "isoformat") else str(s.saved_at),
                    title=book.title,
                    author=book.author,
                    category_id=book.category_id,
                    views=book.views,
                    downloads=book.downloads,
                    has_file=book.has_file,
                    added_at=book.added_at.isoformat() if hasattr(book.added_at, "isoformat") else str(book.added_at),
                    cover_url=getattr(book, "cover_url", None),
                    progress=progress,
                    downloaded=s.book_id in downloaded_ids,
                    file_size_mb=getattr(book, "file_size_mb", 0.0) or None,
                    content_format=_content_format_from_url(getattr(book, "file_url", None)),
                )
            )

        return Ok(GetSavedBooksOutput(books=entries, total=len(entries)))
