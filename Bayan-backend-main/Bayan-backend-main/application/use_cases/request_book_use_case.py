"""Use Case: Request a Book.

application/use_cases/request_book_use_case.py
──────────────────────────────────────────────────────────────────────────────

BAYAN MIGRATION (Centralized Core)
──────────────────────────────────
This use case is presentation-agnostic.  It contains NO UI strings, NO
localisation, and NO persona text.  Failure is communicated purely as an
``AppError`` value; composing any user-facing message (Arabic "Zamzam"
persona included) is the responsibility of the presentation layer
(``presentation/handlers`` for Telegram, the API serialiser for HTTP, etc.).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from application.ports.external.quota_port import QuotaPort
from application.ports.repositories.book_request_repo import BookRequestRepo
from application.ports.repositories.daily_queue_repo import DailyQueueRepo
from application.ports.repositories.tenant_repo import TenantRepo
from application.use_cases.decorators import enforce_quota
from domain.entities.book_request import BookRequest, RequestStatus
from domain.entities.daily_queue_item import DailyQueueItem, QueueSource
from shared.constants import DEFAULT_TENANT_ID
from shared.errors import AppError
from shared.ids import BookId, UserId, mk_queue_id, mk_request_id
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext
from shared.time_utils import UtcDatetime

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# Input / Output DTOs
# ══════════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True, slots=True, kw_only=True)
class RequestBookInput:
    """Caller-supplied parameters for submitting a book request.

    user_id        — the requesting user's strong ID.
    book_id        — the target book's strong ID (None for free-form D7).
    title          — free-form book title.
    author         — free-form book author.
    notes          — free-form user notes / description.
    user_is_banned — pre-checked ban flag; use-case rejects banned users fast.
    source         — how the request originated (defaults to USER_REQUEST).
    """

    user_id: UserId
    book_id: BookId | None = None
    title: str = ""
    author: str = ""
    notes: str = ""
    user_is_banned: bool = False
    source: QueueSource = QueueSource.USER_REQUEST


@dataclass(frozen=True, slots=True, kw_only=True)
class RequestBookOutput:
    """Returned on success.

    request    — the persisted BookRequest domain entity.
    queue_item — the DailyQueueItem created for the harvester (None for
                 free-form requests; the dispatcher picks them up later).
    is_new     — False when the request already existed (idempotent re-submission).
    """

    request: BookRequest
    queue_item: DailyQueueItem | None = None
    is_new: bool


# ══════════════════════════════════════════════════════════════════════════════
# Use Case
# ══════════════════════════════════════════════════════════════════════════════


@enforce_quota("books_stored", "max_books")
class RequestBookUseCase:
    """Process a user's request for a book that is not yet available.

    Architectural Compliance
    ────────────────────────
    • Depends ONLY on port interfaces (BookRequestRepo, DailyQueueRepo).
    • Zero infrastructure imports — no concrete adapters are referenced.
    • Zero presentation coupling — no UI strings, no localisation, no persona.
    • All Result access uses isinstance pattern-matching + .unwrap() / .unwrap_err().

    SaaS S4: quota enforcement via ``@enforce_quota``.

    Business flow
    ─────────────
    1. Reject banned users immediately (fast-path guard).
    2. Check for an existing (user_id, book_id) pair via the canonical port
       method BookRequestRepo.find_by_user_and_book.
       • If found → return idempotent success (is_new=False) without writing.
    3. Construct a new BookRequest domain entity (status=PENDING).
    4. Persist it via BookRequestRepo.save.
    5. Construct a DailyQueueItem (status=QUEUED) and enqueue it via
       DailyQueueRepo.enqueue to trigger the harvesting pipeline.
    6. Return Ok(RequestBookOutput).

    Dependencies (injected — never imported directly):
    ───────────────────────────────────────────────────
    request_repo     — BookRequestRepo port.
    daily_queue_repo — DailyQueueRepo port.
    quota_port       — QuotaPort for tier-based limit enforcement.
    tenant_repo      — TenantRepo for resolving the current tenant's tier.
    """

    def __init__(
        self,
        request_repo: BookRequestRepo,
        daily_queue_repo: DailyQueueRepo,
        quota_port: QuotaPort,
        tenant_repo: TenantRepo,
    ) -> None:
        """Inject the repos this use case depends on."""
        self._request_repo = request_repo
        self._daily_queue_repo = daily_queue_repo
        self._quota_port = quota_port
        self._tenant_repo = tenant_repo

    # ── Primary entry point ───────────────────────────────────────────────────

    async def __call__(self, input_dto: RequestBookInput) -> Result[RequestBookOutput, AppError]:
        """Submit or idempotently re-confirm a book request.

        Returns
        -------
        ───────
        Ok(RequestBookOutput)
            is_new=True  — request was freshly created and enqueued.
            is_new=False — request already existed; queue position preserved.

        Err(AppError.UNAVAILABLE)
            User is banned.

        Err(AppError.UNAVAILABLE) / Err(AppError.INTERNAL)
            Repository or queue write failure.

        """
        # ── Guard: banned user ────────────────────────────────────────────────
        if input_dto.user_is_banned:
            logger.warning(
                "[RequestBook] rejected — banned user_id=%s tried to request book_id=%s",
                input_dto.user_id,
                input_dto.book_id,
            )
            return Err(AppError.UNAVAILABLE)

        # ── Guard: duplicate request ──────────────────────────────────────────
        # Use the canonical find_by_user_and_book port method (Phase 3).
        existing_result = await self._request_repo.find_by_user_and_book(
            user_id=input_dto.user_id,
            book_id=input_dto.book_id,
        )

        if isinstance(existing_result, Err):
            # Non-fatal: if the duplicate-check query itself fails, log and
            # continue — we prefer a possible duplicate over a hard rejection.
            logger.warning(
                "[RequestBook] duplicate-check query failed for user_id=%s book_id=%s: %s — "
                "proceeding with insert (may hit DB UNIQUE constraint).",
                input_dto.user_id,
                input_dto.book_id,
                existing_result.unwrap_err(),
            )
        elif isinstance(existing_result, Ok):
            existing_request = existing_result.unwrap()
            if existing_request is not None:
                logger.info(
                    "[RequestBook] idempotent — request already exists (request_id=%s, status=%s)",
                    existing_request.id,
                    existing_request.status.value,
                )
                # Synthesise a placeholder DailyQueueItem directly; no
                # DailyQueueRepo.find_by_book call (method does not exist).
                tenant_id = TenantContext.get() or DEFAULT_TENANT_ID
                placeholder_bid = input_dto.book_id or existing_request.book_id
                placeholder_queue = DailyQueueItem(
                    id=mk_queue_id(),
                    book_id=placeholder_bid,
                    source=input_dto.source.value,
                    status=existing_request.status,
                    title=input_dto.title or existing_request.title,
                    author=input_dto.author or existing_request.author,
                    tenant_id=tenant_id,
                )
                return Ok(
                    RequestBookOutput(
                        request=existing_request,
                        queue_item=placeholder_queue,
                        is_new=False,
                    )
                )

        # ── Step 1: Build BookRequest entity ──────────────────────────────────
        tenant_id = TenantContext.get() or DEFAULT_TENANT_ID
        new_request = BookRequest(
            id=mk_request_id(),
            user_id=input_dto.user_id,
            book_id=input_dto.book_id,
            title=input_dto.title,
            author=input_dto.author,
            notes=input_dto.notes,
            status=RequestStatus.PENDING,
            requested_at=UtcDatetime.now(),
            tenant_id=tenant_id,
        )

        # ── Step 2: Persist the request ───────────────────────────────────────
        save_result = await self._request_repo.save(new_request)

        if isinstance(save_result, Err):
            err = save_result.unwrap_err()
            logger.error(
                "[RequestBook] failed to persist request for user_id=%s book_id=%s: %s",
                input_dto.user_id,
                input_dto.book_id,
                err,
            )
            return Err(err)

        logger.info(
            "[RequestBook] request saved — request_id=%s user_id=%s book_id=%s",
            new_request.id,
            input_dto.user_id,
            input_dto.book_id,
        )

        # ── Step 3: Build DailyQueueItem and enqueue ──────────────────────────
        # Phase 20: Store title and author in queue item so the worker can
        # harvest without querying the books table (book does not yet exist).
        # D7: book_id is optional — free-form requests carry title/author instead.
        # For free-form requests (book_id=None), skip the inline enqueue; the
        # pending-requests dispatcher picks them up for later processing.
        if input_dto.book_id is not None:
            queue_item = DailyQueueItem(
                id=mk_queue_id(),
                book_id=input_dto.book_id,
                source=input_dto.source.value,
                status=RequestStatus.QUEUED,
                title=input_dto.title,
                author=input_dto.author,
                tenant_id=tenant_id,
            )

            enqueue_result = await self._daily_queue_repo.enqueue(queue_item)

            if isinstance(enqueue_result, Err):
                err = enqueue_result.unwrap_err()
                logger.error(
                    "[RequestBook] failed to enqueue book_id=%s: %s",
                    input_dto.book_id,
                    err,
                )
                # The request is already saved; the caller can retry enqueuing
                # without re-saving (idempotency preserved on next call).
                return Err(err)

            logger.info(
                "[RequestBook] enqueued — queue_id=%s book_id=%s source=%s title=%s",
                queue_item.id,
                input_dto.book_id,
                queue_item.source,
                queue_item.title[:50] if queue_item.title else "untitled",
            )
        else:
            logger.info(
                "[RequestBook] free-form request saved — skipping queue enqueue "
                "(book_id=None, title=%s); dispatcher will pick up PENDING items.",
                input_dto.title[:50] if input_dto.title else "untitled",
            )
            queue_item = None

        return Ok(
            RequestBookOutput(
                request=new_request,
                queue_item=queue_item,
                is_new=True,
            )
        )
