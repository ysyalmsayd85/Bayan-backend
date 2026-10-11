"""application/use_cases/harvest_shared.py.

Shared types, DTOs, constants, and retry classification for the harvest pipeline.

Extracted from harvest_book_use_case.py (965-line god object) in Stage 2.3.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from application.use_cases.notify_user_use_case import NotificationIntent
from domain.entities.daily_queue_item import DailyQueueItem
from shared.errors import AppError
from shared.ids import BookId, UserId
from shared.result import Result

# ── Limits ───────────────────────────────────────────────────────────────────
_MAX_FAILED_SOURCES: int = 5

# ── Phase 19: Maximum retry attempts before permanent rejection ───────────────
_MAX_RETRIES: int = 3


# ── H-10 FIX: retryable-vs-terminal error discrimination ──────────────────────
_RETRYABLE_ERRORS: frozenset[AppError] = frozenset(
    {
        AppError.RATE_LIMITED,
        AppError.UNAVAILABLE,
        AppError.EXTERNAL_ERROR,
        AppError.INTERNAL,
    }
)


def is_retryable(error: AppError) -> bool:
    """Return True when the error is retryable (transient), False when terminal."""
    return error in _RETRYABLE_ERRORS


# ══════════════════════════════════════════════════════════════════════════════
# Internal result types for private helpers
# ══════════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True, slots=True, kw_only=True)
class _SearchResult:
    """Internal: outcome of ``_search_external``."""

    candidates: list[dict]
    found_lang: str


@dataclass(frozen=True, slots=True, kw_only=True)
class _DownloadResult:
    """Internal: outcome of ``_download_payload``."""

    content: bytes
    extension: str
    source: str


# ══════════════════════════════════════════════════════════════════════════════
# Notification dispatch — duck-typed structural port (presentation-agnostic)
# ══════════════════════════════════════════════════════════════════════════════


@runtime_checkable
class _NotificationDispatcherLike(Protocol):
    """Structural shape of the presentation-agnostic notification dispatcher."""

    async def dispatch(self, intents: list[NotificationIntent]) -> Result[int, AppError]: ...


# ══════════════════════════════════════════════════════════════════════════════
# Input / Output DTOs
# ══════════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True, slots=True, kw_only=True)
class HarvestBookInput:
    """Everything the use-case needs for a single harvest cycle."""

    queue_item: DailyQueueItem
    book_title: str
    book_author: str
    admin_user_id: UserId | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class HarvestBookOutput:
    """Returned when the harvest pipeline completes successfully."""

    book_id: BookId
    file_url: str
    file_size_mb: float
    pending_notify_count: int
    audit_event_id: str


@dataclass(frozen=True, slots=True, kw_only=True)
class HarvestFailureReport:
    """Structured failure report produced on each failed stage."""

    book_id: BookId | None
    queue_id: str
    stage: str
    error: AppError
    detail: str
    failed_sources: frozenset[str] = field(default_factory=frozenset)
    retried: bool = False
    rejected: bool = False
    retry_count: int = 0
    terminal: bool = False
