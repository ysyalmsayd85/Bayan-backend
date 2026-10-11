"""Pure domain entity for books.

domain/entities/book.py
─────────────────────────────────────────────────────────────
Only stdlib: dataclasses, typing, datetime
Shared layer: shared.ids, shared.time_utils

PHASE 1 VERIFICATION
────────────────────
File reviewed; no structural changes required.  Already uses
`default_factory=utc_now` correctly (the pattern Phase 1 retro-fits
# onto admin.py and user.py).
#
# DC-Cluster 7 NOTE
# ─────────────────
# `tag_list` is flagged unused by Vulture.  It is the canonical helper
# for splitting `tags` into a list and is consumed by Phase 15's
# `chat_handler._format_book_card`.  Kept verbatim.
#
# BAYAN MIGRATION (Centralized Core — Step 1)
# ───────────────────────────────────────────
# Introduced `file_url`: the universal, presentation-agnostic HTTPS handle
# returned by FileStoragePort.save_file (Cloudflare R2).  This replaces the
# Telegram-only (file_id, file_unique_id) pair as the canonical download
# reference.  `has_file` now reports True when EITHER a universal URL OR the
# legacy Telegram pair is present, so existing rows keep working during the
# transition.  The Telegram fields are retained (nullable) purely for
# backward-compatible reads and will be retired once all rows carry file_url.
# ─────────────────────────────────────────────────────────────
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from shared.ids import BookId, TenantId
from shared.time_utils import utc_now


@dataclass(frozen=True, slots=True, kw_only=True)
class Book:
    """Represents a single book in the Zamzam library catalogue."""

    # ── Tenant ────────────────────────────────────────────────
    tenant_id: TenantId

    # ── Identity ──────────────────────────────────────────────
    id: BookId

    # ── Core bibliographic fields ─────────────────────────────
    title: str
    author: str
    author_id: int | None = None
    description: str = ""
    tags: str = ""
    pub_year: int | None = None

    # ── Taxonomy ──────────────────────────────────────────────
    category_id: int | None = None

    # ── File storage ──────────────────────────────────────────
    file_url: str | None = None
    cover_url: str | None = None
    file_id: str | None = None
    file_unique_id: str | None = None
    file_size_mb: float = 0.0

    # ── Deduplication & provenance ───────────────────────────
    book_hash: str = ""
    work_key: str | None = None
    source_url: str | None = None

    # ── License & access (Phase 7.1) ───────────────────────
    license_type: str | None = None
    license_url: str | None = None
    provenance_source: str | None = None
    access_type: str = "open"
    submitted_by: str | None = None

    # ── Engagement counters ───────────────────────────────────
    views: int = 0
    downloads: int = 0

    # ── Rating denormalization (Stage 5.8) ──────────────────
    # Denormalised aggregates mirrored from BookModel; carried through raw-SQL
    # search rowsets so search results expose the same fields as ORM rows.
    average_rating: float = 0.0
    review_count: int = 0

    # ── Timestamps ────────────────────────────────────────────
    added_at: datetime = field(default_factory=utc_now)

    # ── Domain queries ────────────────────────────────────────

    @property
    def has_file(self) -> bool:
        if self.file_url:
            return True
        return self.file_id is not None and self.file_unique_id is not None

    @property
    def tag_list(self) -> list[str]:
        return self.tags.split() if self.tags else []
