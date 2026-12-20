from __future__ import annotations

import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from application.ports.repositories.reader_repo import ReaderRepo
from application.use_cases.reader.add_bookmark_use_case import (
    AddBookmarkInput,
    AddBookmarkUseCase,
)
from application.use_cases.reader.add_note_use_case import AddNoteInput, AddNoteUseCase
from application.use_cases.reader.delete_bookmark_use_case import DeleteBookmarkInput, DeleteBookmarkUseCase
from application.use_cases.reader.delete_note_anchor_use_case import (
    DeleteNoteAnchorInput,
    DeleteNoteAnchorUseCase,
)
from application.use_cases.reader.delete_note_use_case import DeleteNoteInput, DeleteNoteUseCase
from application.use_cases.reader.get_book_content_use_case import (
    GetBookContentInput,
    GetBookContentUseCase,
)
from application.use_cases.reader.get_bookmarks_use_case import (
    GetBookmarksInput,
    GetBookmarksUseCase,
)
from application.use_cases.reader.get_note_anchor_use_case import (
    GetNoteAnchorInput,
    GetNoteAnchorUseCase,
)
from application.use_cases.reader.get_notes_use_case import GetNotesInput, GetNotesUseCase
from application.use_cases.reader.get_reading_progress_use_case import (
    GetReadingProgressInput,
    GetReadingProgressUseCase,
)
from application.use_cases.reader.update_note_use_case import UpdateNoteInput, UpdateNoteUseCase
from application.use_cases.reader.upsert_note_anchor_use_case import (
    UpsertNoteAnchorInput,
    UpsertNoteAnchorUseCase,
)
from application.use_cases.reader.upsert_reading_progress_use_case import (
    UpsertReadingProgressInput,
    UpsertReadingProgressUseCase,
)
from presentation.api.auth_deps import get_current_user
from presentation.api.dependencies import (
    get_container,
    http_error,
    resolve_dep,
)
from presentation.api.schemas.reader_schema import (
    BookContentExtracting,
    BookContentFailed,
    BookContentOut,
    BookmarkCreate,
    BookmarkListOut,
    BookmarkOut,
    ChapterOut,
    NoteAnchorIn,
    NoteAnchorOut,
    NoteCreate,
    NoteListOut,
    NoteOut,
    NoteUpdate,
    ParagraphOut,
    ReadingProgressCreate,
    ReadingProgressItemOut,
    ReadingProgressListOut,
    ReadingProgressOut,
)
from shared.errors import AppError
from shared.ids import UserId

logger = logging.getLogger("bayan.api.reader")

router = APIRouter(prefix="/books", tags=["reader"])


def get_reader_repo(container: object = Depends(get_container)) -> ReaderRepo:
    return resolve_dep(container, ReaderRepo, "ReaderRepo")  # type: ignore[type-abstract]


def get_get_bookmarks_uc(container: object = Depends(get_container)) -> GetBookmarksUseCase:
    return resolve_dep(container, GetBookmarksUseCase, "GetBookmarksUseCase")


def get_add_bookmark_uc(container: object = Depends(get_container)) -> AddBookmarkUseCase:
    return resolve_dep(container, AddBookmarkUseCase, "AddBookmarkUseCase")


def get_delete_bookmark_uc(container: object = Depends(get_container)) -> DeleteBookmarkUseCase:
    return resolve_dep(container, DeleteBookmarkUseCase, "DeleteBookmarkUseCase")


def get_get_notes_uc(container: object = Depends(get_container)) -> GetNotesUseCase:
    return resolve_dep(container, GetNotesUseCase, "GetNotesUseCase")


def get_add_note_uc(container: object = Depends(get_container)) -> AddNoteUseCase:
    return resolve_dep(container, AddNoteUseCase, "AddNoteUseCase")


def get_delete_note_uc(container: object = Depends(get_container)) -> DeleteNoteUseCase:
    return resolve_dep(container, DeleteNoteUseCase, "DeleteNoteUseCase")


def get_update_note_uc(container: object = Depends(get_container)) -> UpdateNoteUseCase:
    return resolve_dep(container, UpdateNoteUseCase, "UpdateNoteUseCase")


def get_get_note_anchor_uc(container: object = Depends(get_container)) -> GetNoteAnchorUseCase:
    return resolve_dep(container, GetNoteAnchorUseCase, "GetNoteAnchorUseCase")


def get_upsert_note_anchor_uc(container: object = Depends(get_container)) -> UpsertNoteAnchorUseCase:
    return resolve_dep(container, UpsertNoteAnchorUseCase, "UpsertNoteAnchorUseCase")


def get_delete_note_anchor_uc(container: object = Depends(get_container)) -> DeleteNoteAnchorUseCase:
    return resolve_dep(container, DeleteNoteAnchorUseCase, "DeleteNoteAnchorUseCase")


def get_book_content_uc(container: object = Depends(get_container)) -> GetBookContentUseCase:
    return resolve_dep(container, GetBookContentUseCase, "GetBookContentUseCase")


def get_get_reading_progress_uc(container: object = Depends(get_container)) -> GetReadingProgressUseCase:
    return resolve_dep(container, GetReadingProgressUseCase, "GetReadingProgressUseCase")


def get_upsert_reading_progress_uc(container: object = Depends(get_container)) -> UpsertReadingProgressUseCase:
    return resolve_dep(container, UpsertReadingProgressUseCase, "UpsertReadingProgressUseCase")


@router.get("/{book_id}/bookmarks", response_model=BookmarkListOut)
async def list_bookmarks(
    book_id: int,
    current_user: UserId = Depends(get_current_user),
    uc: GetBookmarksUseCase = Depends(get_get_bookmarks_uc),
) -> BookmarkListOut:
    result = await uc(GetBookmarksInput(user_id=current_user, book_id=book_id))
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return BookmarkListOut(
        bookmarks=[BookmarkOut(id=b.id, page=b.page, label=b.label, created_at=b.created_at) for b in output.bookmarks],
        total=output.total,
    )


@router.post("/{book_id}/bookmarks", response_model=BookmarkOut, status_code=201)
async def create_bookmark(
    book_id: int,
    body: BookmarkCreate,
    current_user: UserId = Depends(get_current_user),
    uc: AddBookmarkUseCase = Depends(get_add_bookmark_uc),
) -> BookmarkOut:
    result = await uc(AddBookmarkInput(user_id=current_user, book_id=book_id, page=body.page, label=body.label))
    if result.is_err():
        raise http_error(result.unwrap_err())
    return BookmarkOut(**result.unwrap().__dict__)


@router.delete("/{book_id}/bookmarks/{bookmark_id}", status_code=200)
async def remove_bookmark(
    book_id: int,
    bookmark_id: str,
    current_user: UserId = Depends(get_current_user),
    uc: DeleteBookmarkUseCase = Depends(get_delete_bookmark_uc),
) -> dict:
    result = await uc(DeleteBookmarkInput(bookmark_id=bookmark_id, user_id=current_user))
    if result.is_err():
        raise http_error(result.unwrap_err())
    return {}


@router.get("/{book_id}/notes", response_model=NoteListOut)
async def list_notes(
    book_id: int,
    current_user: UserId = Depends(get_current_user),
    uc: GetNotesUseCase = Depends(get_get_notes_uc),
) -> NoteListOut:
    result = await uc(GetNotesInput(user_id=current_user, book_id=book_id))
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return NoteListOut(
        notes=[
            NoteOut(
                id=n.id,
                page=n.page,
                quote=n.quote,
                note=n.note,
                color=n.color,
                created_at=n.created_at,
                anchor=n.anchor,
            )
            for n in output.notes
        ],
        total=output.total,
    )


@router.post("/{book_id}/notes", response_model=NoteOut, status_code=201)
async def create_note(
    book_id: int,
    body: NoteCreate,
    current_user: UserId = Depends(get_current_user),
    uc: AddNoteUseCase = Depends(get_add_note_uc),
) -> NoteOut:
    result = await uc(
        AddNoteInput(
            user_id=current_user,
            book_id=book_id,
            page=body.page,
            quote=body.quote,
            note=body.note,
            color=body.color,
            anchor=body.anchor,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    return NoteOut(**result.unwrap().__dict__)


@router.delete("/{book_id}/notes/{note_id}", status_code=200)
async def remove_note(
    book_id: int,
    note_id: str,
    current_user: UserId = Depends(get_current_user),
    uc: DeleteNoteUseCase = Depends(get_delete_note_uc),
) -> dict:
    result = await uc(DeleteNoteInput(note_id=note_id, user_id=current_user))
    if result.is_err():
        raise http_error(result.unwrap_err())
    return {}


@router.patch("/{book_id}/notes/{note_id}", response_model=NoteOut)
async def update_note(
    book_id: int,
    note_id: str,
    body: NoteUpdate,
    current_user: UserId = Depends(get_current_user),
    uc: UpdateNoteUseCase = Depends(get_update_note_uc),
) -> NoteOut:
    result = await uc(
        UpdateNoteInput(
            user_id=current_user,
            book_id=book_id,
            note_id=note_id,
            quote=body.quote,
            note=body.note,
            color=body.color,
            anchor=body.anchor,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    return NoteOut(**result.unwrap().__dict__)


@router.get("/{book_id}/notes/{note_id}/anchor", response_model=NoteAnchorOut | None)
async def get_note_anchor(
    book_id: int,
    note_id: str,
    current_user: UserId = Depends(get_current_user),
    uc: GetNoteAnchorUseCase = Depends(get_get_note_anchor_uc),
) -> NoteAnchorOut | None:
    result = await uc(GetNoteAnchorInput(note_id=note_id, user_id=current_user))
    if result.is_err():
        raise http_error(result.unwrap_err())
    anchor = result.unwrap()
    if anchor is None:
        return None
    return NoteAnchorOut(**anchor.__dict__)


@router.put("/{book_id}/notes/{note_id}/anchor", response_model=NoteAnchorOut, status_code=200)
async def upsert_note_anchor(
    book_id: int,
    note_id: str,
    body: NoteAnchorIn,
    current_user: UserId = Depends(get_current_user),
    uc: UpsertNoteAnchorUseCase = Depends(get_upsert_note_anchor_uc),
) -> NoteAnchorOut:
    result = await uc(
        UpsertNoteAnchorInput(
            note_id=note_id,
            user_id=current_user,
            paragraph_index=body.paragraph_index,
            start_offset=body.start_offset,
            end_offset=body.end_offset,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    return NoteAnchorOut(**result.unwrap().__dict__)


@router.delete("/{book_id}/notes/{note_id}/anchor", status_code=200)
async def delete_note_anchor(
    book_id: int,
    note_id: str,
    current_user: UserId = Depends(get_current_user),
    uc: DeleteNoteAnchorUseCase = Depends(get_delete_note_anchor_uc),
) -> dict:
    result = await uc(DeleteNoteAnchorInput(note_id=note_id, user_id=current_user))
    if result.is_err():
        raise http_error(result.unwrap_err())
    return {}


@router.get(
    "/{book_id}/content",
    response_model=BookContentOut,
    responses={
        202: {
            "model": BookContentExtracting,
            "description": "Content is still being extracted",
        },
        400: {
            "model": BookContentFailed,
            "description": "Request cannot be served as content (bad range)",
        },
    },
)
async def get_content(
    book_id: int,
    current_user: UserId = Depends(get_current_user),
    uc: GetBookContentUseCase = Depends(get_book_content_uc),
    from_index: int | None = Query(default=None, alias="from", ge=0),
    to_index: int | None = Query(default=None, alias="to", ge=0),
):
    if from_index is not None and to_index is not None and from_index > to_index:
        raise http_error(AppError.INVALID_ARGUMENT, detail="from must be <= to")
    result = await uc(GetBookContentInput(book_id=book_id, from_index=from_index, to_index=to_index))
    if result.is_err():
        raise http_error(result.unwrap_err())
    content = result.unwrap()
    if content is None:
        return JSONResponse(
            status_code=202,
            content={"status": "EXTRACTING"},
        )
    return BookContentOut(
        book_id=book_id,
        paragraphs=[ParagraphOut(index=p.index, text=p.text, page=p.page) for p in content.paragraphs],
        total_paragraphs=content.total_paragraphs,
        chapters=[ChapterOut(title=c.title, start_index=c.start_index) for c in content.chapters],
        range_start=content.range_start,
        range_end=content.range_end,
        returned_count=content.returned_count,
        has_more=content.has_more,
    )


@router.get("/{book_id}/reading-progress", response_model=ReadingProgressOut | None)
async def get_reading_progress(
    book_id: int,
    current_user: UserId = Depends(get_current_user),
    uc: GetReadingProgressUseCase = Depends(get_get_reading_progress_uc),
) -> ReadingProgressOut | None:
    result = await uc(GetReadingProgressInput(user_id=current_user, book_id=book_id))
    if result.is_err():
        raise http_error(result.unwrap_err())
    progress = result.unwrap()
    if progress is None:
        return None
    return ReadingProgressOut(page=progress.page, percent=progress.percent, updated_at=progress.updated_at)


@router.put("/{book_id}/reading-progress")
async def upsert_reading_progress(
    book_id: int,
    body: ReadingProgressCreate,
    current_user: UserId = Depends(get_current_user),
    uc: UpsertReadingProgressUseCase = Depends(get_upsert_reading_progress_uc),
) -> ReadingProgressOut:
    result = await uc(
        UpsertReadingProgressInput(
            user_id=current_user,
            book_id=book_id,
            page=body.page,
            percent=body.percent,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    saved = result.unwrap()
    return ReadingProgressOut(page=saved.page, percent=saved.percent, updated_at=saved.updated_at)


# ── /users/me/reading-progress aliases ─────────────────────────────────────
# Frontend contract (lib/api/reading-progress.ts) uses /users/me/... paths;
# these routes delegate to the same use cases as the /books/{id} variants.

reader_progress_router = APIRouter(prefix="/users/me/reading-progress", tags=["reader"])


@reader_progress_router.get("/{book_id}", response_model=ReadingProgressOut | None)
async def get_my_reading_progress(
    book_id: int,
    current_user: UserId = Depends(get_current_user),
    uc: GetReadingProgressUseCase = Depends(get_get_reading_progress_uc),
) -> ReadingProgressOut | None:
    result = await uc(GetReadingProgressInput(user_id=current_user, book_id=book_id))
    if result.is_err():
        raise http_error(result.unwrap_err())
    progress = result.unwrap()
    if progress is None:
        return None
    return ReadingProgressOut(page=progress.page, percent=progress.percent, updated_at=progress.updated_at)


@reader_progress_router.put("/{book_id}")
async def put_my_reading_progress(
    book_id: int,
    body: ReadingProgressCreate,
    current_user: UserId = Depends(get_current_user),
    uc: UpsertReadingProgressUseCase = Depends(get_upsert_reading_progress_uc),
) -> ReadingProgressOut:
    result = await uc(
        UpsertReadingProgressInput(
            user_id=current_user,
            book_id=book_id,
            page=body.page,
            percent=body.percent,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    saved = result.unwrap()
    return ReadingProgressOut(page=saved.page, percent=saved.percent, updated_at=saved.updated_at)


@reader_progress_router.get("", response_model=ReadingProgressListOut)
async def list_my_reading_progress(
    current_user: UserId = Depends(get_current_user),
    reader_repo: ReaderRepo = Depends(get_reader_repo),
) -> ReadingProgressListOut:
    result = await reader_repo.list_reading_progress_since(
        current_user,
        datetime(1970, 1, 1, tzinfo=UTC),
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    records = [
        ReadingProgressItemOut(
            book_id=p.book_id,
            page=p.page,
            percent=p.percent,
            updated_at=p.updated_at.isoformat(),
        )
        for p in result.unwrap()
    ]
    return ReadingProgressListOut(records=records, total=len(records))
