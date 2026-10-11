"""Content report domain entity (Phase 7.3)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from shared.time_utils import UtcDatetime, utc_now


@dataclass(frozen=True)
class ContentReport:
    id: str
    book_id: int | None = None
    reporter_id: str | None = None
    reason: str = ""
    description: str = ""
    status: str = "open"
    resolved_by: str | None = None
    resolution_note: str = ""
    created_at: UtcDatetime = field(default_factory=utc_now)
    resolved_at: datetime | None = None
    target_type: str = "book"
    target_id: str | None = None

    def resolve(self, *, resolved_by: str, note: str = "") -> ContentReport:
        return ContentReport(
            id=self.id,
            book_id=self.book_id,
            reporter_id=self.reporter_id,
            reason=self.reason,
            description=self.description,
            status="resolved",
            resolved_by=resolved_by,
            resolution_note=note,
            created_at=self.created_at,
            resolved_at=utc_now(),
            target_type=self.target_type,
            target_id=self.target_id,
        )

    def dismiss(self, *, resolved_by: str, note: str = "") -> ContentReport:
        return ContentReport(
            id=self.id,
            book_id=self.book_id,
            reporter_id=self.reporter_id,
            reason=self.reason,
            description=self.description,
            status="dismissed",
            resolved_by=resolved_by,
            resolution_note=note,
            created_at=self.created_at,
            resolved_at=utc_now(),
            target_type=self.target_type,
            target_id=self.target_id,
        )

    def takedown(self, *, resolved_by: str, note: str = "") -> ContentReport:
        return ContentReport(
            id=self.id,
            book_id=self.book_id,
            reporter_id=self.reporter_id,
            reason=self.reason,
            description=self.description,
            status="taken_down",
            resolved_by=resolved_by,
            resolution_note=note,
            created_at=self.created_at,
            resolved_at=utc_now(),
            target_type=self.target_type,
            target_id=self.target_id,
        )
