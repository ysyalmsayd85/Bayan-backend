from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field, model_validator


class BookmarkOut(BaseModel):
    id: str
    page: int
    label: str = ""
    created_at: datetime | str | None = None


class BookmarkCreate(BaseModel):
    page: int = Field(..., ge=1)
    label: str = ""


class BookmarkListOut(BaseModel):
    bookmarks: list[BookmarkOut] = []
    total: int = 0


class NoteAnchorIn(BaseModel):
    paragraph_index: int = Field(..., ge=0)
    start_offset: int = Field(..., ge=0)
    end_offset: int = Field(..., gt=0)

    @model_validator(mode="after")
    def validate_range(self) -> NoteAnchorIn:
        if self.end_offset <= self.start_offset:
            raise ValueError("end_offset must be greater than start_offset")
        return self


class NoteAnchorOut(BaseModel):
    paragraph_index: int
    start_offset: int
    end_offset: int


class NoteOut(BaseModel):
    id: str
    page: int
    quote: str = ""
    note: str = ""
    color: str = "yellow"
    created_at: datetime | str | None = None
    anchor: NoteAnchorOut | None = None


class NoteCreate(BaseModel):
    page: int = Field(..., ge=1)
    quote: str = ""
    note: str = ""
    color: str = "yellow"
    anchor: NoteAnchorIn | None = None


class NoteUpdate(BaseModel):
    quote: str | None = None
    note: str | None = None
    color: str | None = None
    anchor: NoteAnchorIn | None = None


class NoteListOut(BaseModel):
    notes: list[NoteOut] = []
    total: int = 0


class ParagraphOut(BaseModel):
    index: int
    text: str
    page: int = 1


class ChapterOut(BaseModel):
    title: str
    start_index: int = 0


class ExtractionOut(BaseModel):
    """Summary of how the book content was produced."""

    engine: str = ""
    quality: str = ""
    method: str | None = None
    confidence: float | None = None
    page_count: int | None = None


class BookContentOut(BaseModel):
    status: str = "ready"
    book_id: int
    language: str = ""
    paragraphs: list[ParagraphOut] = []
    total_paragraphs: int = 0
    chapters: list[ChapterOut] = []
    extraction: ExtractionOut | None = None
    range_start: int | None = None
    range_end: int | None = None
    returned_count: int = 0
    has_more: bool = False


class BookContentExtracting(BaseModel):
    status: str = "EXTRACTING"
    progress_percent: float | None = None
    eta_seconds: float | None = None


class BookContentFailed(BaseModel):
    """Canonical failure envelope for GET /books/{id}/content.

    Mirrors the frontend ``BookContentFailed`` type (lib/api/reader.ts) so the
    reader can render a typed error state instead of an untyped crash.
    """

    status: str = "FAILED"
    reason: str | None = None


class ReadingProgressOut(BaseModel):
    page: int
    percent: float = 0.0
    updated_at: datetime | str | None = None


class ReadingProgressItemOut(BaseModel):
    book_id: int
    page: int
    percent: float = 0.0
    updated_at: datetime | str | None = None


class ReadingProgressListOut(BaseModel):
    records: list[ReadingProgressItemOut] = []
    total: int = 0


class ReadingProgressCreate(BaseModel):
    page: int = Field(..., ge=1)
    percent: float = Field(0.0, ge=0.0, le=100.0)
    # R30: the frontend reading-progress sync (lib/api/reading-progress.ts,
    # offline enqueue in lib/db/indexed-db.ts + sw.js) sends total_pages for
    # per-book progress bookkeeping. It is accepted explicitly rather than
    # silently dropped by pydantic's default extra-field ignore so the
    # API contract matches what the client sends. Not persisted today.
    total_pages: int | None = Field(None, ge=1)
