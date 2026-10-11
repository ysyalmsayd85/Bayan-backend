"""Resolve users to notify about an available book.

application/use_cases/notify_user_use_case.py

BAYAN MIGRATION (Centralized Core — Step 3)
───────────────────────────────────────────
This use case used to deliver the book directly via ``TelegramPort`` and mark
each request FULFILLED/FAILED inline.  In the centralized architecture the
background harvester (and any other caller) must NOT talk to a presentation
gateway.  Delivery is now a presentation concern.

New responsibility
──────────────────
Resolve the book and every PENDING request waiting on it, then RETURN a list
of presentation-agnostic ``NotificationIntent`` DTOs.  An external notifier
(the Telegram bot, the API push service, the mobile push worker, …) consumes
these intents, performs the actual delivery, and marks the request FULFILLED.

What changed
────────────
• ``TelegramPort`` dependency REMOVED — constructor takes only repositories.
• All hardcoded Arabic UI message templates removed — message composition and
  localisation move to the presentation layer.
• ``execute`` no longer sends and no longer mutates request status; it only
  enumerates who should be notified and how to reach the file.
• ``NotifyUsersInput`` / ``NotifyUsersOutput`` stay backward-compatible:
  existing fields are retained (so untouched callers keep working) and new
  ``file_url`` / ``intents`` / ``pending_count`` fields are added.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.book_request_repo import BookRequestRepo
from domain.entities.book import Book
from domain.entities.book_request import BookRequest
from shared.errors import AppError
from shared.ids import BookId, UserId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)

_NOTIFICATION_BATCH_SIZE: int = 20


# ── Internal helper types ──────────────────────────────────────────────────
@dataclass(frozen=True, slots=True, kw_only=True)
class _ResolvedContext:
    """Result of loading the book and its pending requests."""

    book: Book
    pending_requests: list[BookRequest]


# ── Notification intent (presentation-agnostic) ────────────────────────────
@dataclass(frozen=True, slots=True, kw_only=True)
class NotificationIntent:
    """A single 'deliver book X to user Y' instruction for the presentation layer.

    Carries everything a notifier needs to deliver and localise WITHOUT this
    use case knowing anything about Telegram, web push, or e-mail:

    user_id        — recipient.
    book_id        — the now-available book.
    title / author — for composing a localised message.
    file_url       — universal download URL (Cloudflare R2); may be None for a
                     legacy channel-indexed book that only has a Telegram id.
    legacy_file_id — legacy Telegram file_id fallback (transition only).
    requested_lang / found_lang — so the notifier can pick the right wording.
    tenant_id      — the tenant that owns the originating request; used to
                     route to the correct per-tenant Redis stream.
    notification_type — the notification category; matched against the
                     recipient's ``notification_preferences`` at dispatch so
                     opted-out channels are skipped.
    """

    user_id: UserId
    book_id: BookId
    title: str
    author: str
    file_url: str | None
    legacy_file_id: str | None
    requested_lang: str
    found_lang: str
    tenant_id: str | None = None
    notification_type: str = "book_available"


# ── Input / Output DTOs ────────────────────────────────────────────────────
@dataclass(frozen=True, slots=True, kw_only=True)
class NotifyUsersInput:
    """Parameters for resolving the notification fan-out."""

    book_id: BookId
    file_url: str | None = None  # universal R2 URL (preferred)
    cached_file_id: str | None = None  # deprecated alias / legacy handle
    batch_size: int = _NOTIFICATION_BATCH_SIZE
    requested_lang: str = "ar"
    found_lang: str = "ar"


@dataclass(frozen=True, slots=True, kw_only=True)
class NotifyUsersOutput:
    """Result of the resolution.

    intents       — the list of NotificationIntent to be delivered downstream.
    pending_count — number of users awaiting delivery (== len(intents)).

    Backward-compatibility fields (retained so existing callers keep working;
    they are 0 here because this use case no longer performs delivery):
    notified_count / failed_count / fulfilled_count.
    """

    intents: list[NotificationIntent] = field(default_factory=list)
    pending_count: int = 0
    notified_count: int = 0
    failed_count: int = 0
    fulfilled_count: int = 0


# ── Use Case ───────────────────────────────────────────────────────────────
class NotifyUsersUseCase:
    """Resolve every PENDING request waiting on a book and return delivery intents.

    Compliance
    ──────────
    • Depends only on repository Port interfaces — zero presentation gateways.
    • Returns clean DTOs; no UI strings, no Telegram, no side-effect delivery.
    """

    def __init__(self, request_repo: BookRequestRepo, book_repo: BookRepo) -> None:
        """Inject the repos this use case depends on."""
        self._request_repo = request_repo
        self._book_repo = book_repo

    # ═══════════════════════════════════════════════════════════════════════
    # Helper: load the book and all its pending requests
    # ═══════════════════════════════════════════════════════════════════════
    async def _resolve_book_for_request(self, book_id: BookId) -> Result[_ResolvedContext, AppError]:
        """Load the book and the pending requests that target it.

        Uses the targeted ``get_pending_requests_for_book`` query so every
        requester waiting on this book is included — previously the global
        ``get_pending_requests(limit=500)`` + in-memory filter could silently
        drop a book's requesters once the global PENDING backlog exceeded 500.
        """
        book_result = await self._book_repo.get_by_id(book_id)
        if isinstance(book_result, Err):
            return Err(book_result.unwrap_err())
        book = book_result.unwrap()

        requests_result = await self._request_repo.get_pending_requests_for_book(book_id, limit=500)
        if isinstance(requests_result, Err):
            return Err(requests_result.unwrap_err())
        pending = requests_result.unwrap()
        return Ok(_ResolvedContext(book=book, pending_requests=pending))

    # ═══════════════════════════════════════════════════════════════════════
    # Primary entry point
    # ═══════════════════════════════════════════════════════════════════════
    async def __call__(self, input_dto: NotifyUsersInput) -> Result[NotifyUsersOutput, AppError]:
        """Resolve the fan-out and return delivery intents (no delivery here)."""
        ctx_res = await self._resolve_book_for_request(input_dto.book_id)
        if isinstance(ctx_res, Err):
            return Err(ctx_res.unwrap_err())
        ctx = ctx_res.unwrap()
        book = ctx.book
        pending = ctx.pending_requests

        if not pending:
            return Ok(NotifyUsersOutput())

        # Prefer the universal URL; fall back to any provided/legacy handle.
        file_url: str | None = input_dto.file_url or book.file_url
        legacy_file_id: str | None = input_dto.cached_file_id or book.file_id

        intents: list[NotificationIntent] = [
            NotificationIntent(
                user_id=req.user_id,
                book_id=book.id,
                title=book.title,
                author=book.author,
                file_url=file_url,
                legacy_file_id=legacy_file_id,
                requested_lang=input_dto.requested_lang,
                found_lang=input_dto.found_lang,
                tenant_id=req.tenant_id,
            )
            for req in pending
        ]

        logger.info(
            "[Notify] resolved %d pending notification intent(s) for book_id=%s",
            len(intents),
            input_dto.book_id,
        )

        return Ok(
            NotifyUsersOutput(
                intents=intents,
                pending_count=len(intents),
            )
        )
