"""Compliance API schemas (Phase 7.2 + 7.3)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

# ── Content Reports (7.3) ────────────────────────────────────────────────


class ReportContentIn(BaseModel):
    reason: str
    description: str = ""


class ReportReviewIn(BaseModel):
    reason: str
    description: str = ""


class ContentReportOut(BaseModel):
    id: str
    book_id: int | None = None
    reporter_id: str | None = None
    reason: str
    description: str = ""
    status: str = "open"
    resolved_by: str | None = None
    resolution_note: str = ""
    created_at: datetime | str | None = None
    resolved_at: datetime | str | None = None
    target_type: str = "book"
    target_id: str | None = None


class ListContentReportsOut(BaseModel):
    reports: list[ContentReportOut] = Field(default_factory=list)


class ResolveReportIn(BaseModel):
    action: str = "resolved"
    note: str = ""


# ── Self-Publishing (7.2) ────────────────────────────────────────────────


class SubmitBookIn(BaseModel):
    title: str
    author: str
    description: str = ""
    tags: str = ""
    category_id: int | None = None
    file_url: str
    file_size_mb: float = 0.0
    license_type: str
    license_url: str | None = None


class SelfPubSubmissionOut(BaseModel):
    id: str
    title: str
    author: str
    description: str = ""
    tags: str = ""
    category_id: int | None = None
    file_url: str = ""
    file_size_mb: float = 0.0
    license_type: str = ""
    license_url: str | None = None
    status: str = "pending"
    review_note: str = ""
    book_id: int | None = None
    created_at: datetime | str | None = None
    reviewed_at: datetime | str | None = None


class ListSubmissionsOut(BaseModel):
    submissions: list[SelfPubSubmissionOut] = Field(default_factory=list)


class ReviewSubmissionIn(BaseModel):
    action: str = "approved"
    note: str = ""
    book_id: int | None = None


class ListMyReportsOut(BaseModel):
    results: list[ContentReportOut] = Field(default_factory=list)
    total: int = 0


# ── Upload URL for self-publishing ────────────────────────────────────────


class UploadUrlFileIn(BaseModel):
    filename: str
    size_bytes: int
    content_type: str


class UploadUrlRequestIn(BaseModel):
    files: list[UploadUrlFileIn]


class UploadUrlResultOut(BaseModel):
    filename: str
    object_key: str | None = None
    upload_url: str | None = None
    error: str | None = None


class UploadUrlsResponseOut(BaseModel):
    items: list[UploadUrlResultOut]
