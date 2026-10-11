"""Pydantic schemas for the bulk upload pipeline."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class UploadUrlFileIn(BaseModel):
    """Single file entry in the upload-urls request body."""

    filename: str = Field(..., description="Original filename with extension, e.g. book.pdf")
    size_bytes: int = Field(..., ge=1, description="File size in bytes")
    content_type: str = Field(..., description="MIME type of the file")


class UploadUrlsIn(BaseModel):
    """Request body for POST /admin/books/upload-urls."""

    files: list[UploadUrlFileIn] = Field(..., max_length=500)


class UploadUrlResultItemOut(BaseModel):
    """Per-file result — either an upload_url or an error."""

    filename: str
    object_key: str | None = None
    upload_url: str | None = None
    error: str | None = None


class UploadUrlsOut(BaseModel):
    """Response body for POST /admin/books/upload-urls."""

    items: list[UploadUrlResultItemOut]


# ── Ingest endpoint schemas ────────────────────────────────────────────────


class IngestItemIn(BaseModel):
    """Single file entry in the ingest request body."""

    object_key: str = Field(..., description="R2 object key returned by upload-urls")
    filename: str = Field(..., description="Original filename")


class IngestItemsIn(BaseModel):
    """Request body for POST /admin/books/ingest."""

    items: list[IngestItemIn]


class IngestJobOut(BaseModel):
    """Per-job result for the ingest response."""

    id: str
    object_key: str
    original_filename: str
    size_bytes: int
    status: str
    kind: str = "file"
    error_detail: str | None = None


class IngestJobsOut(BaseModel):
    """Response body for POST /admin/books/ingest."""

    jobs: list[IngestJobOut]


# ── Ingest-job management schemas (Phase 4) ───────────────────────────────


class IngestJobDetailOut(BaseModel):
    """Full job representation for list / detail endpoints."""

    id: str
    object_key: str
    original_filename: str
    size_bytes: int
    status: str
    kind: str = "file"
    parent_job_id: str | None = None
    classification_hint: str | None = None
    extracted_title: str | None = None
    extracted_author: str | None = None
    category_id: int | None = None
    classification_confidence: float | None = None
    book_id: int | None = None
    error_detail: str | None = None
    child_counts: dict[str, int] | None = None
    # These are `datetime`, not `str`: the repo returns the raw column values.
    # Declaring them as `str` made Pydantic reject every row, so the whole
    # list endpoint 500'd and the Ingest Jobs tab always read "0 jobs" as soon
    # as one job existed.
    created_at: datetime | None = None
    updated_at: datetime | None = None


class IngestJobsListOut(BaseModel):
    """Paginated response for GET /admin/books/ingest-jobs."""

    items: list[IngestJobDetailOut]
    total: int
    page: int
    page_size: int


class UpdateIngestJobIn(BaseModel):
    """Request body for PUT /admin/books/ingest-jobs/{id}."""

    title: str | None = None
    author: str | None = None
    category_id: int | None = None


class UpdateIngestJobOut(BaseModel):
    """Response body for PUT /admin/books/ingest-jobs/{id}."""

    id: str
    book_id: int | None = None
    status: str
    message: str
