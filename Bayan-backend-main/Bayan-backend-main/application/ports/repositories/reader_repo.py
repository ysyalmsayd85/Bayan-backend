from __future__ import annotations

from datetime import datetime
from typing import Protocol, runtime_checkable

from domain.entities.book_content import BookContent
from domain.entities.bookmark import Bookmark
from domain.entities.reader_note import NoteAnchor, ReaderNote
from domain.entities.reading_progress import ReadingProgress
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Result


@runtime_checkable
class ReaderRepo(Protocol):
    async def get_bookmarks(self, user_id: UserId, book_id: int) -> Result[list[Bookmark], AppError]: ...

    async def add_bookmark(self, bookmark: Bookmark) -> Result[Bookmark, AppError]: ...

    async def delete_bookmark(self, bookmark_id: str, user_id: UserId) -> Result[None, AppError]: ...

    async def get_notes(self, user_id: UserId, book_id: int) -> Result[list[ReaderNote], AppError]: ...

    async def add_note(self, note: ReaderNote) -> Result[ReaderNote, AppError]: ...

    async def update_note(
        self,
        note_id: str,
        user_id: UserId,
        book_id: int = 0,
        quote: str | None = None,
        note: str | None = None,
        color: str | None = None,
        anchor: NoteAnchor | None = None,
    ) -> Result[ReaderNote, AppError]: ...

    async def delete_note(self, note_id: str, user_id: UserId) -> Result[None, AppError]: ...

    # ── Note anchors (Stage 5.15) ───────────────────────────────────────
    async def get_note_anchor(self, note_id: str, user_id: UserId) -> Result[NoteAnchor | None, AppError]: ...

    async def upsert_note_anchor(
        self,
        note_id: str,
        user_id: UserId,
        anchor: NoteAnchor,
    ) -> Result[NoteAnchor, AppError]: ...

    async def delete_note_anchor(self, note_id: str, user_id: UserId) -> Result[None, AppError]: ...

    async def get_book_content(self, book_id: int) -> Result[BookContent | None, AppError]: ...

    async def upsert_book_content(self, content: BookContent) -> Result[None, AppError]: ...

    async def get_reading_progress(self, user_id: UserId, book_id: int) -> Result[ReadingProgress | None, AppError]: ...

    async def upsert_reading_progress(self, progress: ReadingProgress) -> Result[ReadingProgress, AppError]: ...

    # ── Sync deltas (F4 offline protocol) ─────────────────────────────
    async def list_reading_progress_since(
        self, user_id: UserId, since: datetime
    ) -> Result[list[ReadingProgress], AppError]: ...

    async def list_bookmarks_since(self, user_id: UserId, since: datetime) -> Result[list[Bookmark], AppError]: ...

    async def list_notes_since(self, user_id: UserId, since: datetime) -> Result[list[ReaderNote], AppError]: ...
