"""Self-publishing submission domain entity (Phase 7.2)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from shared.time_utils import UtcDatetime, utc_now


@dataclass(frozen=True)
class SelfPubSubmission:
    id: str
    user_id: str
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
    reviewed_by: str | None = None
    review_note: str = ""
    book_id: int | None = None
    created_at: UtcDatetime = field(default_factory=utc_now)
    reviewed_at: datetime | None = None

    def approve(self, *, reviewed_by: str, book_id: int, note: str = "") -> SelfPubSubmission:
        return SelfPubSubmission(
            id=self.id,
            user_id=self.user_id,
            title=self.title,
            author=self.author,
            description=self.description,
            tags=self.tags,
            category_id=self.category_id,
            file_url=self.file_url,
            file_size_mb=self.file_size_mb,
            license_type=self.license_type,
            license_url=self.license_url,
            status="approved",
            reviewed_by=reviewed_by,
            review_note=note,
            book_id=book_id,
            created_at=self.created_at,
            reviewed_at=utc_now(),
        )

    def reject(self, *, reviewed_by: str, note: str = "") -> SelfPubSubmission:
        return SelfPubSubmission(
            id=self.id,
            user_id=self.user_id,
            title=self.title,
            author=self.author,
            description=self.description,
            tags=self.tags,
            category_id=self.category_id,
            file_url=self.file_url,
            file_size_mb=self.file_size_mb,
            license_type=self.license_type,
            license_url=self.license_url,
            status="rejected",
            reviewed_by=reviewed_by,
            review_note=note,
            book_id=None,
            created_at=self.created_at,
            reviewed_at=utc_now(),
        )
