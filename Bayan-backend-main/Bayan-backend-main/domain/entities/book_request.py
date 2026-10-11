"""Pure domain entity for book requests.

domain/entities/book_request.py
─────────────────────────────────────────────────────────────
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, unique

from shared.ids import BookId, RequestId, TenantId, UserId
from shared.time_utils import utc_now


@unique
class RequestStatus(Enum):
    """Lifecycle of a user's book request."""

    PENDING = "pending"
    QUEUED = "queued"
    PROCESSING = "processing"
    FULFILLED = "fulfilled"
    FAILED = "failed"
    REJECTED = "rejected"

    # ── Convenience predicates ────────────────────────────────

    @property
    def is_terminal(self) -> bool:
        return self in (
            RequestStatus.FULFILLED,
            RequestStatus.FAILED,
            RequestStatus.REJECTED,
        )

    @property
    def is_active(self) -> bool:
        return self in (RequestStatus.QUEUED, RequestStatus.PROCESSING)

    @property
    def can_transition_to(self) -> frozenset[RequestStatus]:
        _transitions: dict[RequestStatus, frozenset[RequestStatus]] = {
            RequestStatus.PENDING: frozenset({RequestStatus.QUEUED, RequestStatus.FAILED}),
            RequestStatus.QUEUED: frozenset({RequestStatus.PROCESSING, RequestStatus.FAILED}),
            RequestStatus.PROCESSING: frozenset({RequestStatus.FULFILLED, RequestStatus.FAILED}),
            RequestStatus.FAILED: frozenset({RequestStatus.QUEUED, RequestStatus.REJECTED}),
            RequestStatus.FULFILLED: frozenset(),
            RequestStatus.REJECTED: frozenset(),
        }
        return _transitions[self]

    def is_legal_transition(self, next_status: RequestStatus) -> bool:
        return next_status in self.can_transition_to


@dataclass(frozen=True, slots=True, kw_only=True)
class BookRequest:
    """Represents a user's request for a book that is not yet available.

    When ``book_id`` is ``None`` the request is a *free-form* request
    that carries its own ``title`` / ``author`` / ``notes`` metadata
    instead of referencing an existing book row.
    """

    # ── Tenant ────────────────────────────────────────────────
    tenant_id: TenantId

    # ── Identity ──────────────────────────────────────────────
    id: RequestId

    # ── Ownership ─────────────────────────────────────────────
    user_id: UserId
    book_id: BookId | None = None

    # ── Free-form metadata (D7) ───────────────────────────────
    title: str = ""
    author: str = ""
    notes: str = ""

    # ── State machine ─────────────────────────────────────────
    status: RequestStatus = RequestStatus.PENDING

    # ── Timestamps ────────────────────────────────────────────
    requested_at: datetime | None = field(default_factory=utc_now)

    # ── Domain queries ────────────────────────────────────────

    @property
    def is_terminal(self) -> bool:
        return self.status.is_terminal

    @property
    def is_active(self) -> bool:
        return self.status.is_active

    def can_transition_to(self, next_status: RequestStatus) -> bool:
        return self.status.is_legal_transition(next_status)

    def with_status(self, new_status: RequestStatus) -> BookRequest:
        if not self.status.is_legal_transition(new_status):
            raise ValueError(
                f"Illegal status transition: {self.status.value!r} -> {new_status.value!r} on request {self.id!r}."
            )
        return BookRequest(
            tenant_id=self.tenant_id,
            id=self.id,
            user_id=self.user_id,
            book_id=self.book_id,
            status=new_status,
            requested_at=self.requested_at,
        )

    def __repr__(self) -> str:
        return (
            f"BookRequest("
            f"id={self.id!r}, "
            f"user={self.user_id!r}, "
            f"book={self.book_id!r}, "
            f"status={self.status.value!r}, "
            f"requested_at={self.requested_at.isoformat() if self.requested_at is not None else None!r})"
        )
