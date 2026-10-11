"""Use Case: Harvest Book.

application/use_cases/harvest_book_use_case.py
──────────────────────────────────────────────────────────────────────────────

BAYAN MIGRATION (Centralized Core — Step 3)
───────────────────────────────────────────
The harvest pipeline is now fully decoupled from Telegram and runs purely
against the DB and object storage (Cloudflare R2):

• ``_persist_and_publish`` (was ``_persist_and_upload``) saves the downloaded
  bytes to ``FileStoragePort`` — which, in production, is R2 — and the returned
  HTTPS URL is the PERMANENT storage handle.  The temp-file deletion step is
  gone: the saved object IS the file, not a throwaway upload source.
• ``UploadBookUseCase`` no longer uploads to Telegram; it patches
  ``Book.file_url``.  This use case reads the resulting ``file_url``.
• ``admin_user_id`` is no longer required or forwarded (it existed only to push
  the file into a Telegram admin chat).  It is kept optional for caller
  compatibility but is never used by the pipeline.
• All hardcoded Arabic / persona ("Baba") UI strings have been removed; failure
  reports now carry a neutral, structured English ``detail`` for logging.  Any
  user/admin-facing wording is the presentation layer's responsibility.
• Notification fan-out is resolved here: ``NotifyUsersUseCase`` returns delivery
  intents which are then forwarded to an injected, presentation-agnostic
  notification dispatcher (the actual delivery + request-status finalisation
  is performed by that dispatcher's adapter, never by this use case).

C-1 FIX (dropped-notification gap closed)
──────────────────────────────────────────
Previously ``_notify_and_close`` read only ``pending_count`` and discarded the
resolved ``intents``, so nothing downstream ever delivered to waiting users.
The intents are now captured and handed to ``notification_dispatcher`` when one
is wired.  The dispatcher is OPTIONAL: when absent, the use case emits a loud
WARNING (instead of silently dropping delivery) so the gap is observable until
the dispatcher/adapter is registered in the composition root.

H-10 FIX (retryable-vs-terminal discrimination)
────────────────────────────────────────────────
``_handle_failure`` previously retried EVERY failure up to ``_MAX_RETRIES``,
even terminal ones such as ``NOT_FOUND`` — wasting full retry cycles on items
that can never succeed.  A module-level ``is_retryable(error)`` classifier now
gates the decision: transient errors (RATE_LIMITED / UNAVAILABLE /
EXTERNAL_ERROR / INTERNAL) are re-queued while retries remain; terminal errors
are REJECTED immediately.  ``HarvestFailureReport.terminal`` records which path
was taken.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

__all__ = [
    "HarvestBookInput",
    "HarvestBookOutput",
    "HarvestBookUseCase",
    "HarvestFailureReport",
    "is_retryable",
]

from application.ports.external.file_storage_port import FileStoragePort
from application.ports.external.scraper_port import ScraperPort
from application.ports.repositories.audit_repo import AuditRepo
from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.book_request_repo import BookRequestRepo
from application.ports.repositories.daily_queue_repo import DailyQueueRepo
from application.services.categorization_service import CategorizationService
from application.use_cases.harvest_classify import classify_and_update_category
from application.use_cases.harvest_download import download_payload, persist_and_publish
from application.use_cases.harvest_search import search_external
from application.use_cases.harvest_shared import (
    _MAX_RETRIES,
    HarvestBookInput,
    HarvestBookOutput,
    HarvestFailureReport,
    _DownloadResult,
    _NotificationDispatcherLike,
    _SearchResult,
    is_retryable,
)
from application.use_cases.notify_user_use_case import (
    NotifyUsersInput,
    NotifyUsersUseCase,
)
from application.use_cases.upload_book_use_case import (
    UploadBookUseCase,
)
from domain.entities.audit_event import AuditEvent
from domain.entities.book_request import RequestStatus
from domain.entities.daily_queue_item import DailyQueueItem
from domain.services.language_detect import detect_primary_language
from shared.errors import AppError
from shared.ids import BookId, TenantId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# Use Case
# ══════════════════════════════════════════════════════════════════════════════


class HarvestBookUseCase:
    """Orchestrates the complete harvest pipeline for a single ``DailyQueueItem``.

    Compliance
    ──────────
    • C-1  — Zero infrastructure imports; all dependencies via Port interfaces.
    • C-4  — isinstance + .unwrap() / .unwrap_err() throughout; no .value.
    • C-5  — AuditEvent written on successful harvest; keyword args used.
    • M-1  — execute() decomposed into private helpers; complexity ≤ B each.
    • Bayan — zero Telegram/presentation coupling; storage = object store (R2).

    Phase 19 Compliance
    ───────────────────
    • Retry logic centralised in ``_handle_failure`` private helper.
    • On failure: ``increment_retries`` → re-queue (QUEUED) or reject (REJECTED).
    • ``_MAX_RETRIES = 3``: after 3 consecutive failures the item is REJECTED.
    • All three failure stages (search / download / publish) share the same
      retry path.

    Dependencies (injected via constructor, never imported directly):
    ──────────────────────────────────────────────────────────────────
    book_repo               — ``BookRepo`` port.
    request_repo            — ``BookRequestRepo`` port.
    queue_repo              — ``DailyQueueRepo`` port.
    audit_repo              — ``AuditRepo`` port.
    scraper                 — ``ScraperPort`` port (external catalogues).
    file_storage            — ``FileStoragePort`` port (object storage / R2).
    upload_use_case         — ``UploadBookUseCase`` (patches Book.file_url).
    notify_use_case         — ``NotifyUsersUseCase`` (resolves notification intents).
    notification_dispatcher — OPTIONAL presentation-agnostic dispatcher that
                              delivers the resolved intents.  When ``None`` the
                              use case logs a WARNING instead of silently
                              dropping delivery (C-1 guard).
    """

    def __init__(
        self,
        tenant_id: TenantId,
        book_repo: BookRepo,
        request_repo: BookRequestRepo,
        queue_repo: DailyQueueRepo,
        audit_repo: AuditRepo,
        scraper: ScraperPort,
        file_storage: FileStoragePort,
        upload_use_case: UploadBookUseCase,
        notify_use_case: NotifyUsersUseCase,
        notification_dispatcher: _NotificationDispatcherLike | None = None,
        categorizer: CategorizationService | None = None,
    ) -> None:
        """Inject the ports and sub-use-cases this harvester depends on."""
        self._tenant_id = tenant_id
        self._book_repo = book_repo
        self._request_repo = request_repo
        self._queue_repo = queue_repo
        self._audit = audit_repo
        self._scraper = scraper
        self._file_storage = file_storage
        self._upload = upload_use_case
        self._notify = notify_use_case
        self._dispatcher = notification_dispatcher
        # Phase B: optional 48-category classifier. When None, harvested books
        # keep their inherited category_id (no reclassification).
        self._categorizer = categorizer

    # ══════════════════════════════════════════════════════════════════════════
    # Phase 19: Private retry/rejection helper  (complexity ≤ B)
    # ══════════════════════════════════════════════════════════════════════════

    async def _handle_failure(
        self,
        queue_item: DailyQueueItem,
        stage: str,
        error: AppError,
        detail: str,
        failed_sources: set[str] | None = None,
    ) -> HarvestFailureReport:
        """Central failure handler implementing the retry mechanism (Phase 19).

        Steps:
          1. Increment the item's retries counter atomically.
          2. If new_count < _MAX_RETRIES → mark status QUEUED (will be retried).
          3. If new_count >= _MAX_RETRIES → mark status REJECTED (permanent).
          4. Return a ``HarvestFailureReport`` with retry metadata for logging.

        This helper never raises — all errors are logged and swallowed so
        that the ``execute()`` caller can still return a clean ``Err``.

        Args:
            queue_item: The queue item that just failed.
            stage: Pipeline stage — "search", "download", or "publish".
            error: The AppError that caused the failure.
            detail: Neutral English diagnostic for logging.
            failed_sources: Optional set of source names that failed (download stage).

        """
        queue_id = queue_item.id
        if queue_item.book_id is None:
            return HarvestFailureReport(
                book_id=None,
                queue_id=str(queue_id),
                stage="unknown",
                error=AppError.INVALID_INPUT,
                detail="book_id is None on queue item",
            )
        qid_str = str(queue_id)
        new_count = 0
        retried = False
        rejected = False

        # ── Step 1: increment retries counter ────────────────────────────────
        retry_result = await self._queue_repo.increment_retries(queue_id)
        if isinstance(retry_result, Ok):
            new_count = retry_result.unwrap()
        else:
            # Non-fatal: log and fall through to rejection to avoid stuck items.
            logger.error(
                "[Harvest._handle_failure] increment_retries failed for "
                "qid=%s stage=%s: %s — falling through to REJECTED.",
                qid_str,
                stage,
                retry_result.unwrap_err(),
            )
            new_count = _MAX_RETRIES  # treat as exhausted

        # ── Step 2: decide next status ────────────────────────────────────────
        # H-10 FIX: القرار الآن يعتمد على شرطين معاً:
        #   (أ) أن يكون الخطأ قابلاً لإعادة المحاولة (عابراً)، و
        #   (ب) ألا تكون المحاولات قد نفدت.
        # خطأ نهائي (NOT_FOUND / FILE_TOO_LARGE / INVALID_INPUT) يُرفَض فوراً
        # بلا إهدار محاولات على عنصر لا أمل في نجاحه.
        retryable = is_retryable(error)

        if retryable and new_count < _MAX_RETRIES:
            # Re-queue: worker will pick it up again on the next poll cycle.
            next_status = RequestStatus.QUEUED
            retried = True
            logger.warning(
                "[Harvest] RETRY  stage=%s  qid=%s  book_id=%s  error=%s  retries=%d/%d — transient error, re-queuing.",
                stage,
                qid_str,
                int(queue_item.book_id),
                error.name,
                new_count,
                _MAX_RETRIES,
            )
        else:
            # Reject permanently — either the error is terminal, or retries
            # have been exhausted.
            next_status = RequestStatus.REJECTED
            rejected = True
            if not retryable:
                logger.error(
                    "[Harvest] REJECTED  stage=%s  qid=%s  book_id=%s  error=%s  — terminal error, no retry attempted.",
                    stage,
                    qid_str,
                    int(queue_item.book_id),
                    error.name,
                )
            else:
                logger.error(
                    "[Harvest] REJECTED  stage=%s  qid=%s  book_id=%s  error=%s  "
                    "retries=%d/%d — max retries reached, giving up.",
                    stage,
                    qid_str,
                    int(queue_item.book_id),
                    error.name,
                    new_count,
                    _MAX_RETRIES,
                )

        # ── Step 3: apply the status transition ───────────────────────────────
        mark_result = await self._queue_repo.mark_status(queue_id, next_status)
        if isinstance(mark_result, Err):
            logger.error(
                "[Harvest._handle_failure] mark_status(%s) failed for qid=%s: %s",
                next_status.value,
                qid_str,
                mark_result.unwrap_err(),
            )

        return HarvestFailureReport(
            book_id=queue_item.book_id,
            queue_id=qid_str,
            stage=stage,
            error=error,
            detail=detail,
            failed_sources=frozenset(failed_sources) if failed_sources else frozenset(),
            retried=retried,
            rejected=rejected,
            retry_count=new_count,
            terminal=not retryable,
        )

    # ══════════════════════════════════════════════════════════════════════════
    # Private helper 1: language-aware two-pass scraper search  (complexity ≤ B)
    # ══════════════════════════════════════════════════════════════════════════

    async def _search_external(
        self,
        query: str,
        primary_lang: str,
        fallback_lang: str,
    ) -> Result[_SearchResult, AppError]:
        """Run a two-pass external search — delegates to harvest_search module."""
        return await search_external(
            scraper=self._scraper,
            query=query,
            primary_lang=primary_lang,
            fallback_lang=fallback_lang,
        )

    # ══════════════════════════════════════════════════════════════════════════
    # Private helper 2: fallback download loop  (complexity ≤ B)
    # ══════════════════════════════════════════════════════════════════════════

    async def _download_payload(
        self,
        candidates: list[dict],
    ) -> Result[_DownloadResult, tuple[AppError, frozenset[str]]]:
        """Attempt to download from each candidate — delegates to harvest_download."""
        return await download_payload(
            scraper=self._scraper,
            candidates=candidates,
        )

    # ══════════════════════════════════════════════════════════════════════════
    # Private helper 3: persist bytes → publish file_url → BookRepo patch
    # ══════════════════════════════════════════════════════════════════════════

    async def _persist_and_publish(
        self,
        download: _DownloadResult,
        book_id: BookId,
        title: str,
        author: str,
    ) -> Result[str, AppError]:
        """Save downloaded bytes to object storage — delegates to harvest_download."""
        return await persist_and_publish(
            file_storage=self._file_storage,
            upload_use_case=self._upload,
            download=download,
            book_id=book_id,
            title=title,
            author=author,
        )

    # ══════════════════════════════════════════════════════════════════════════
    # Private helper 4: resolve notifications + finalise queue item
    # ══════════════════════════════════════════════════════════════════════════

    async def _classify_and_update_category(self, book_id: BookId) -> None:
        """Reclassify a freshly-harvested book — delegates to harvest_classify."""
        if self._categorizer is None:
            return
        await classify_and_update_category(
            book_repo=self._book_repo,
            categorizer=self._categorizer,
            book_id=book_id,
        )

    # ══════════════════════════════════════════════════════════════════════════
    # Private helper 5: resolve notifications + finalise queue item
    # ══════════════════════════════════════════════════════════════════════════

    async def _notify_and_close(
        self,
        book_id: BookId,
        queue_item: DailyQueueItem,
        file_url: str,
        requested_lang: str,
        found_lang: str,
    ) -> int:
        """Mark the queue item FULFILLED and fan out notifications.

        Forwards the resolved intents to the injected dispatcher for delivery.

        Returns the number of users queued for downstream notification.  Actual
        delivery is performed by the dispatcher's presentation-layer adapter;
        this use case never talks to Telegram directly.

        C-1: the resolved ``intents`` are no longer discarded — they are handed
        to ``self._dispatcher`` when one is wired.  When no dispatcher is
        present, a WARNING is logged so the (temporary) delivery gap is visible.

        FIX ④ (ordering / consistency-window)
        ──────────────────────────────────────
        The queue item is NO LONGER marked FULFILLED *before* the outbox write.
        Doing so risked an inconsistent state: if ``dispatch`` failed, the item
        was already FULFILLED yet no notification rows existed, so delivery was
        silently lost and the worker would never retry. The item is now closed
        as FULFILLED only after the intents have been durably handed off (or
        when there is nothing/no-one to deliver to). On a dispatch failure the
        item is returned to QUEUED so a later worker cycle hits the storage
        cache fast-path and re-resolves + re-dispatches (idempotent thanks to
        the outbox's partial-unique index).
        """
        notify_result = await self._notify(
            NotifyUsersInput(
                book_id=book_id,
                file_url=file_url,
                requested_lang=requested_lang,
                found_lang=found_lang,
            )
        )

        if isinstance(notify_result, Err):
            # Resolution itself failed — do NOT close the item; leave it in
            # PROCESSING so the failure is visible and not masked as success.
            logger.error(
                "[Harvest._notify_and_close] notification resolution failed for book_id=%s: %s",
                book_id,
                notify_result.unwrap_err(),
            )
            return 0

        output = notify_result.unwrap()
        intents = output.intents
        count: int = output.pending_count

        logger.info(
            "[Harvest._notify_and_close] resolved %d notification intent(s) — book_id=%s",
            count,
            book_id,
        )

        # No pending requests for this book (e.g. proactively harvested via
        # daily-discovery): nothing to deliver — close the item successfully.
        if not intents:
            await self._queue_repo.mark_status(queue_item.id, RequestStatus.FULFILLED)
            return count

        if self._dispatcher is None:
            # C-1 guard: make the dropped-delivery condition LOUD instead of
            # silent.  The file IS published; only delivery is unwired, so we
            # still close the item to avoid endless reprocessing.
            logger.warning(
                "[Harvest._notify_and_close] %d intent(s) resolved for book_id=%s "
                "but NO dispatcher is wired — delivery is NOT happening.",
                count,
                book_id,
            )
            await self._queue_repo.mark_status(queue_item.id, RequestStatus.FULFILLED)
            return count

        dispatch_result = await self._dispatcher.dispatch(intents)
        if isinstance(dispatch_result, Err):
            # Outbox write failed (transient): re-queue so a later cycle retries
            # resolution + dispatch via the cache fast-path. Do NOT mark FULFILLED.
            logger.error(
                "[Harvest._notify_and_close] dispatch failed for book_id=%s: %s — "
                "re-queuing for a later delivery attempt.",
                book_id,
                dispatch_result.unwrap_err(),
            )
            await self._queue_repo.mark_status(queue_item.id, RequestStatus.QUEUED)
            return count

        logger.info(
            "[Harvest._notify_and_close] dispatched %d intent(s) — book_id=%s",
            count,
            book_id,
        )
        await self._queue_repo.mark_status(queue_item.id, RequestStatus.FULFILLED)
        return count

    # ══════════════════════════════════════════════════════════════════════════
    # Primary entry point — thin orchestration shell  (complexity ≤ B)
    # ══════════════════════════════════════════════════════════════════════════

    async def __call__(self, input_dto: HarvestBookInput) -> Result[HarvestBookOutput, AppError]:
        """Run the full harvest pipeline for one queue item.

        Responsible only for:
          1. Terminal-item guard.
          2. Language detection.
          3. Storage cache fast-path.
          4. Delegating to helpers (search / download / publish / notify).
          5. Writing the success AuditEvent.
          6. Returning Ok / Err.

        Failure branches call ``_handle_failure`` which implements the
        retry/rejection logic (Phase 19).

        Returns
        -------
        ───────
        ``Ok(HarvestBookOutput)``
            Pipeline completed; file stored in R2 and notification intents
            resolved.  ``audit_event_id`` is populated for the caller.

        ``Err(AppError)``
            The ``AppError`` encodes the failure class.

        """
        item = input_dto.queue_item
        book_id = item.book_id
        title = input_dto.book_title
        author = input_dto.book_author

        logger.info(
            "[Harvest] starting — queue_id=%s book_id=%s title=%r",
            item.id,
            book_id,
            title[:60],
        )

        # ── Guard: skip terminal items ────────────────────────────────────────
        if item.status.is_terminal:
            logger.warning(
                "[Harvest] skipping terminal item — queue_id=%s status=%s",
                item.id,
                item.status.value,
            )
            return Err(AppError.INVALID_INPUT)

        if book_id is None:
            return Err(AppError.INVALID_INPUT)

        # ── Transition: QUEUED → PROCESSING ──────────────────────────────────
        await self._queue_repo.mark_status(item.id, RequestStatus.PROCESSING)

        # ── Language detection ────────────────────────────────────────────────
        query = f"{title} {author}".strip()
        requested_lang: str = detect_primary_language(query)
        primary_lang: str = requested_lang
        fallback_lang: str = "en" if requested_lang == "ar" else "ar"

        logger.info(
            "[Harvest] language — requested=%r primary=%r fallback=%r",
            requested_lang,
            primary_lang,
            fallback_lang,
        )

        # ── Storage cache fast-path ───────────────────────────────────────────
        if book_id is None:
            cache_check = Err(AppError.NOT_FOUND)
        else:
            cache_check = await self._book_repo.get_by_id(book_id)
        if isinstance(cache_check, Ok):
            cached_book = cache_check.unwrap()
            if cached_book.has_file:
                logger.info("[Harvest] cache hit — skipping scrape for book_id=%s", book_id)
                cache_found_lang = getattr(cached_book, "language", None) or requested_lang
                cached_url = cached_book.file_url or (str(cached_book.file_id) if cached_book.file_id else "")
                notified = await self._notify_and_close(
                    book_id=book_id,
                    queue_item=item,
                    file_url=cached_url,
                    requested_lang=requested_lang,
                    found_lang=cache_found_lang,
                )
                return Ok(
                    HarvestBookOutput(
                        book_id=book_id,
                        file_url=cached_url,
                        file_size_mb=cached_book.file_size_mb,
                        pending_notify_count=notified,
                        audit_event_id="",  # cache hit — no new upload audit
                    )
                )

        # ── Step 1: External search (helper 1) ────────────────────────────────
        search_outcome = await self._search_external(
            query=query,
            primary_lang=primary_lang,
            fallback_lang=fallback_lang,
        )
        if isinstance(search_outcome, Err):
            logger.warning("[Harvest] scraper returned no results — book_id=%s", book_id)
            report = await self._handle_failure(
                queue_item=item,
                stage="search",
                error=AppError.NOT_FOUND,
                detail=f"search stage found no candidates for {title!r}",
            )
            logger.error(
                "[Harvest] FAILURE stage=search retried=%s rejected=%s retry_count=%d",
                report.retried,
                report.rejected,
                report.retry_count,
            )
            return Err(AppError.NOT_FOUND)

        search_data: _SearchResult = search_outcome.unwrap()
        found_lang: str = search_data.found_lang
        logger.info(
            "[Harvest] %d candidates found — found_lang=%r",
            len(search_data.candidates),
            found_lang,
        )

        # ── Step 2: Download (helper 2) ───────────────────────────────────────
        dl_outcome = await self._download_payload(search_data.candidates)
        if isinstance(dl_outcome, Err):
            _error, failed_sources = dl_outcome.unwrap_err()
            report = await self._handle_failure(
                queue_item=item,
                stage="download",
                error=AppError.UNAVAILABLE,
                detail=(f"download stage exhausted all sources for {title!r}; failed={sorted(failed_sources)}"),
                failed_sources=set(failed_sources),
            )
            logger.error(
                "[Harvest] FAILURE stage=download book_id=%s failed_sources=%s retried=%s rejected=%s retry_count=%d",
                book_id,
                failed_sources,
                report.retried,
                report.rejected,
                report.retry_count,
            )
            return Err(AppError.UNAVAILABLE)

        download: _DownloadResult = dl_outcome.unwrap()

        # ── Step 3: Persist + Publish (helper 3) ──────────────────────────────
        publish_outcome = await self._persist_and_publish(
            download=download,
            book_id=book_id,
            title=title,
            author=author,
        )
        if isinstance(publish_outcome, Err):
            err = publish_outcome.unwrap_err()
            report = await self._handle_failure(
                queue_item=item,
                stage="publish",
                error=err,
                detail=f"publish stage failed for {title!r}: {err}",
            )
            logger.error(
                "[Harvest] FAILURE stage=publish book_id=%s err=%s retried=%s rejected=%s retry_count=%d",
                book_id,
                err,
                report.retried,
                report.rejected,
                report.retry_count,
            )
            return Err(err)

        file_url: str = publish_outcome.unwrap()

        # ── Step 3.5 (Phase B): real 48-category classification ──────────────
        # Now that the book carries real metadata (title/author/description),
        # reclassify it across the full 48-category tree and patch category_id.
        await self._classify_and_update_category(book_id)

        # ── Step 4: Resolve notifications + close queue item (helper 4) ───────
        pending_notify = await self._notify_and_close(
            book_id=book_id,
            queue_item=item,
            file_url=file_url,
            requested_lang=requested_lang,
            found_lang=found_lang,
        )

        # ── Step 5: Write harvest success audit event (admin-triggered only) ──
        audit_id = ""  # default: no audit persisted
        if input_dto.admin_user_id is not None:
            audit_id = str(uuid.uuid4())
            audit_event = AuditEvent(
                id=audit_id,
                tenant_id=self._tenant_id,
                timestamp=datetime.now(tz=UTC),
                actor_id=input_dto.admin_user_id,
                action="BOOK_HARVESTED",
                metadata={
                    "book_id": str(book_id),
                    "queue_id": str(item.id),
                    "found_lang": found_lang,
                    "requested_lang": requested_lang,
                    "source": download.source,
                    "pending_notifications": pending_notify,
                },
            )
            audit_result = await self._audit.log_event(audit_event)
            if isinstance(audit_result, Err):
                # Non-fatal: harvest succeeded; log and continue.
                logger.warning(
                    "[Harvest] audit write failed for book_id=%s: %s",
                    book_id,
                    audit_result.unwrap_err(),
                )

        logger.info(
            "[Harvest] complete — book_id=%s pending_notify=%d requested=%r found=%r",
            book_id,
            pending_notify,
            requested_lang,
            found_lang,
        )

        return Ok(
            HarvestBookOutput(
                book_id=book_id,
                file_url=file_url,
                file_size_mb=0.0,  # populated by UploadBookOutput via adapter
                pending_notify_count=pending_notify,
                audit_event_id=audit_id,
            )
        )
