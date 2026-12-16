from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.ports.repositories.reader_repo import ReaderRepo
from domain.entities.book_content import BookContent, Chapter, Paragraph
from domain.entities.bookmark import Bookmark
from domain.entities.reader_note import NoteAnchor, ReaderNote
from domain.entities.reading_progress import ReadingProgress
from infrastructure.database.reader_models import (
    BookContentModel,
    BookmarkModel,
    ReaderNoteAnchorModel,
    ReaderNoteModel,
    ReadingProgressModel,
)
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


def _coerce_book_id_int(book_id: object) -> int:
    if isinstance(book_id, bool) or not isinstance(book_id, int | str):
        raise ValueError(f"Invalid book_id type: {type(book_id)!r}")
    value = int(book_id)
    if isinstance(book_id, str) and not book_id.strip():
        raise ValueError("book_id must not be empty")
    if value < 1:
        raise ValueError("book_id must be positive")
    return value


logger = logging.getLogger(__name__)


def _to_note_anchor(model: ReaderNoteAnchorModel | None) -> NoteAnchor | None:
    if model is None:
        return None
    return NoteAnchor(
        paragraph_index=model.paragraph_index,
        start_offset=model.start_offset,
        end_offset=model.end_offset,
    )


class SqlalchemyReaderRepo(ReaderRepo):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def get_bookmarks(self, user_id: UserId, book_id: int) -> Result[list[Bookmark], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(BookmarkModel)
                    .where(BookmarkModel.user_id == str(user_id), BookmarkModel.book_id == book_id)
                    .order_by(BookmarkModel.created_at.desc())
                )
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok(
                [
                    Bookmark(
                        id=m.id,
                        user_id=UserId(m.user_id),
                        book_id=m.book_id,
                        page=m.page,
                        label=m.label,
                        created_at=m.created_at,
                    )
                    for m in models
                ]
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReaderRepo.get_bookmarks] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def add_bookmark(self, bookmark: Bookmark) -> Result[Bookmark, AppError]:
        try:
            async with self._session_factory() as session:
                model = BookmarkModel(
                    id=bookmark.id,
                    user_id=str(bookmark.user_id),
                    book_id=bookmark.book_id,
                    page=bookmark.page,
                    label=bookmark.label,
                    created_at=bookmark.created_at,
                )
                session.add(model)
                await session.commit()
            return Ok(bookmark)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReaderRepo.add_bookmark] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def delete_bookmark(self, bookmark_id: str, user_id: UserId) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = delete(BookmarkModel).where(
                    BookmarkModel.id == bookmark_id,
                    BookmarkModel.user_id == str(user_id),
                )
                result = await session.execute(stmt)
                await session.commit()
                if result.rowcount == 0:
                    return Err(AppError.NOT_FOUND)
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReaderRepo.delete_bookmark] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_notes(self, user_id: UserId, book_id: int) -> Result[list[ReaderNote], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(ReaderNoteModel)
                    .where(ReaderNoteModel.user_id == str(user_id), ReaderNoteModel.book_id == book_id)
                    .order_by(ReaderNoteModel.created_at.desc())
                )
                result = await session.execute(stmt)
                models = result.scalars().all()
                anchors = await self._load_anchors_for_notes(session, [m.id for m in models])
            return Ok(
                [
                    ReaderNote(
                        id=m.id,
                        user_id=UserId(m.user_id),
                        book_id=m.book_id,
                        page=m.page,
                        quote=m.quote,
                        note=m.note,
                        color=m.color,
                        created_at=m.created_at,
                        anchor=anchors.get(m.id),
                    )
                    for m in models
                ]
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReaderRepo.get_notes] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    @staticmethod
    async def _load_anchors_for_notes(
        session: AsyncSession,
        note_ids: list[str],
    ) -> dict[str, NoteAnchor]:
        if not note_ids:
            return {}
        stmt = select(ReaderNoteAnchorModel).where(ReaderNoteAnchorModel.note_id.in_(note_ids))
        result = await session.execute(stmt)
        return {m.note_id: _to_note_anchor(m) for m in result.scalars().all()}

    async def add_note(self, note: ReaderNote) -> Result[ReaderNote, AppError]:
        try:
            async with self._session_factory() as session:
                model = ReaderNoteModel(
                    id=note.id,
                    user_id=str(note.user_id),
                    book_id=note.book_id,
                    page=note.page,
                    quote=note.quote,
                    note=note.note,
                    color=note.color,
                    created_at=note.created_at,
                )
                session.add(model)
                if note.anchor is not None:
                    session.add(
                        ReaderNoteAnchorModel(
                            note_id=note.id,
                            paragraph_index=note.anchor.paragraph_index,
                            start_offset=note.anchor.start_offset,
                            end_offset=note.anchor.end_offset,
                        )
                    )
                await session.commit()
            return Ok(note)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReaderRepo.add_note] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def update_note(
        self,
        note_id: str,
        user_id: UserId,
        book_id: int = 0,
        quote: str | None = None,
        note: str | None = None,
        color: str | None = None,
        anchor: NoteAnchor | None = None,
    ) -> Result[ReaderNote, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(ReaderNoteModel).where(
                    ReaderNoteModel.id == note_id,
                    ReaderNoteModel.user_id == str(user_id),
                )
                if book_id:
                    stmt = stmt.where(ReaderNoteModel.book_id == book_id)
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
                if model is None:
                    return Err(AppError.NOT_FOUND)
                if quote is not None:
                    model.quote = quote
                if note is not None:
                    model.note = note
                if color is not None:
                    model.color = color
                model.updated_at = datetime.now(UTC)
                if anchor is not None:
                    anchor_row = await session.get(ReaderNoteAnchorModel, note_id)
                    if anchor_row is None:
                        anchor_row = ReaderNoteAnchorModel(note_id=note_id)
                        session.add(anchor_row)
                    anchor_row.paragraph_index = anchor.paragraph_index
                    anchor_row.start_offset = anchor.start_offset
                    anchor_row.end_offset = anchor.end_offset
                    anchor_row.updated_at = datetime.now(UTC)
                await session.commit()
                await session.refresh(model)
                anchor_model = await session.get(ReaderNoteAnchorModel, note_id)
            return Ok(
                ReaderNote(
                    id=model.id,
                    user_id=UserId(model.user_id),
                    book_id=model.book_id,
                    page=model.page,
                    quote=model.quote,
                    note=model.note,
                    color=model.color,
                    created_at=model.created_at,
                    anchor=_to_note_anchor(anchor_model),
                )
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReaderRepo.update_note] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_note_anchor(
        self,
        note_id: str,
        user_id: UserId,
    ) -> Result[NoteAnchor | None, AppError]:
        try:
            async with self._session_factory() as session:
                owner_check = await session.execute(
                    select(ReaderNoteModel.id).where(
                        ReaderNoteModel.id == note_id,
                        ReaderNoteModel.user_id == str(user_id),
                    )
                )
                if owner_check.scalar_one_or_none() is None:
                    return Err(AppError.NOT_FOUND)
                anchor_model = await session.get(ReaderNoteAnchorModel, note_id)
            return Ok(_to_note_anchor(anchor_model))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReaderRepo.get_note_anchor] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def upsert_note_anchor(
        self,
        note_id: str,
        user_id: UserId,
        anchor: NoteAnchor,
    ) -> Result[NoteAnchor, AppError]:
        try:
            async with self._session_factory() as session:
                owner_check = await session.execute(
                    select(ReaderNoteModel.id).where(
                        ReaderNoteModel.id == note_id,
                        ReaderNoteModel.user_id == str(user_id),
                    )
                )
                if owner_check.scalar_one_or_none() is None:
                    return Err(AppError.NOT_FOUND)
                anchor_row = await session.get(ReaderNoteAnchorModel, note_id)
                if anchor_row is None:
                    anchor_row = ReaderNoteAnchorModel(note_id=note_id)
                    session.add(anchor_row)
                anchor_row.paragraph_index = anchor.paragraph_index
                anchor_row.start_offset = anchor.start_offset
                anchor_row.end_offset = anchor.end_offset
                anchor_row.updated_at = datetime.now(UTC)
                await session.commit()
            return Ok(anchor)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReaderRepo.upsert_note_anchor] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def delete_note_anchor(self, note_id: str, user_id: UserId) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                owner_check = await session.execute(
                    select(ReaderNoteModel.id).where(
                        ReaderNoteModel.id == note_id,
                        ReaderNoteModel.user_id == str(user_id),
                    )
                )
                if owner_check.scalar_one_or_none() is None:
                    return Err(AppError.NOT_FOUND)
                result = await session.execute(
                    delete(ReaderNoteAnchorModel).where(ReaderNoteAnchorModel.note_id == note_id)
                )
                await session.commit()
                if result.rowcount == 0:
                    return Err(AppError.NOT_FOUND)
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReaderRepo.delete_note_anchor] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def delete_note(self, note_id: str, user_id: UserId) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = delete(ReaderNoteModel).where(
                    ReaderNoteModel.id == note_id,
                    ReaderNoteModel.user_id == str(user_id),
                )
                result = await session.execute(stmt)
                await session.commit()
                if result.rowcount == 0:
                    return Err(AppError.NOT_FOUND)
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReaderRepo.delete_note] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_book_content(self, book_id: int) -> Result[BookContent | None, AppError]:
        try:
            normalized_book_id = _coerce_book_id_int(book_id)
        except ValueError:
            logger.warning("[ReaderRepo.get_book_content] invalid book_id=%r", book_id)
            return Err(AppError.INVALID_ARGUMENT)
        try:
            async with self._session_factory() as session:
                stmt = select(BookContentModel).where(BookContentModel.book_id == normalized_book_id)
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            if model is None:
                return Ok(None)
            paragraphs = [
                Paragraph(index=p.get("index", i), text=p.get("text", ""), page=p.get("page", 1))
                for i, p in enumerate(model.paragraphs or [])
            ]
            chapters = [
                Chapter(title=c.get("title", ""), start_index=c.get("start_index", 0)) for c in model.chapters or []
            ]
            return Ok(
                BookContent(
                    book_id=str(model.book_id),
                    paragraphs=paragraphs,
                    total_paragraphs=model.total_paragraphs,
                    chapters=chapters,
                    extracted_at=model.extracted_at,
                )
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReaderRepo.get_book_content] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def upsert_book_content(self, content: BookContent) -> Result[None, AppError]:
        try:
            normalized_book_id = _coerce_book_id_int(content.book_id)
        except ValueError:
            logger.warning("[ReaderRepo.upsert_book_content] invalid book_id=%r", content.book_id)
            return Err(AppError.INVALID_ARGUMENT)
        try:
            async with self._session_factory() as session:
                stmt = select(BookContentModel).where(BookContentModel.book_id == normalized_book_id)
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
                if model is None:
                    model = BookContentModel(book_id=normalized_book_id)
                    session.add(model)
                model.paragraphs = [{"index": p.index, "text": p.text, "page": p.page} for p in content.paragraphs]
                model.total_paragraphs = content.total_paragraphs
                model.chapters = [{"title": c.title, "start_index": c.start_index} for c in content.chapters]
                model.extracted_at = datetime.now(UTC)
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReaderRepo.upsert_book_content] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_reading_progress(self, user_id: UserId, book_id: int) -> Result[ReadingProgress | None, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(ReadingProgressModel).where(
                    ReadingProgressModel.user_id == str(user_id),
                    ReadingProgressModel.book_id == book_id,
                )
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            if model is None:
                return Ok(None)
            return Ok(
                ReadingProgress(
                    id=model.id,
                    user_id=UserId(model.user_id),
                    book_id=model.book_id,
                    page=model.page,
                    percent=model.percent,
                    updated_at=model.updated_at,
                )
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReaderRepo.get_reading_progress] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def upsert_reading_progress(self, progress: ReadingProgress) -> Result[ReadingProgress, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    pg_insert(ReadingProgressModel)
                    .values(
                        id=progress.id,
                        user_id=str(progress.user_id),
                        book_id=progress.book_id,
                        page=progress.page,
                        percent=progress.percent,
                        updated_at=progress.updated_at,
                    )
                    .on_conflict_do_update(
                        index_elements=["user_id", "book_id"],
                        set_={
                            "page": progress.page,
                            "percent": progress.percent,
                            "updated_at": progress.updated_at,
                        },
                    )
                    .returning(ReadingProgressModel)
                )
                result = await session.execute(stmt)
                row = result.scalar_one()
                await session.commit()
            return Ok(
                ReadingProgress(
                    id=row.id,
                    user_id=UserId(row.user_id),
                    book_id=row.book_id,
                    page=row.page,
                    percent=row.percent,
                    updated_at=row.updated_at,
                )
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReaderRepo.upsert_reading_progress] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def list_reading_progress_since(
        self, user_id: UserId, since: datetime
    ) -> Result[list[ReadingProgress], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(ReadingProgressModel)
                    .where(
                        ReadingProgressModel.user_id == str(user_id),
                        ReadingProgressModel.updated_at > since,
                    )
                    .order_by(ReadingProgressModel.updated_at.asc())
                )
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok(
                [
                    ReadingProgress(
                        id=m.id,
                        user_id=UserId(m.user_id),
                        book_id=m.book_id,
                        page=m.page,
                        percent=m.percent,
                        updated_at=m.updated_at,
                    )
                    for m in models
                ]
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReaderRepo.list_reading_progress_since] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def list_bookmarks_since(self, user_id: UserId, since: datetime) -> Result[list[Bookmark], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(BookmarkModel)
                    .where(
                        BookmarkModel.user_id == str(user_id),
                        BookmarkModel.created_at > since,
                    )
                    .order_by(BookmarkModel.created_at.asc())
                )
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok(
                [
                    Bookmark(
                        id=m.id,
                        user_id=UserId(m.user_id),
                        book_id=m.book_id,
                        page=m.page,
                        label=m.label,
                        created_at=m.created_at,
                    )
                    for m in models
                ]
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReaderRepo.list_bookmarks_since] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def list_notes_since(self, user_id: UserId, since: datetime) -> Result[list[ReaderNote], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(ReaderNoteModel)
                    .where(
                        ReaderNoteModel.user_id == str(user_id),
                        ReaderNoteModel.created_at > since,
                    )
                    .order_by(ReaderNoteModel.created_at.asc())
                )
                result = await session.execute(stmt)
                models = result.scalars().all()
                anchors = await self._load_anchors_for_notes(session, [m.id for m in models])
            return Ok(
                [
                    ReaderNote(
                        id=m.id,
                        user_id=UserId(m.user_id),
                        book_id=m.book_id,
                        page=m.page,
                        quote=m.quote,
                        note=m.note,
                        color=m.color,
                        created_at=m.created_at,
                        anchor=anchors.get(m.id),
                    )
                    for m in models
                ]
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReaderRepo.list_notes_since] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)
