"""Daily Discovery Pipeline — Use Case.

application/use_cases/run_daily_discovery_use_case.py
──────────────────────────────────────────────────────────────────────────────

"""

from __future__ import annotations

import asyncio
import logging
import os
import uuid
from dataclasses import dataclass, field
from typing import Final

from application.ports.external.cache_port import CachePort
from application.ports.external.discovery_port import (
    DiscoveredBook,
    DiscoveryPort,
)
from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.daily_queue_repo import DailyQueueRepo
from config.settings import get_settings
from domain.entities.book import Book
from domain.entities.book_request import RequestStatus
from domain.entities.daily_queue_item import DailyQueueItem
from domain.services.book_hash import generate_book_hash
from shared.errors import AppError
from shared.ids import BookId, QueueId, TenantId
from shared.result import Ok, Result  # ← تم حذف Err
from shared.time_utils import utc_now

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# Configuration
# ══════════════════════════════════════════════════════════════════════════════

# Default subject → category-id map.  Mirrors legacy
# ``discovery__1_.CATEGORY_SUBJECT_MAP`` so existing data continues to
# bucket consistently.
DEFAULT_SUBJECTS_MAP: Final[dict[int, str]] = {
    # ── 1. الروايات والقصص ──────────────────────────────────────────
    10: "fiction",  # روايات عالمية مترجمة
    11: "arabic_literature",  # أدب عربي
    12: "science_fiction",  # خيال علمي وفانتازيا
    13: "mystery",  # أدب بوليسي وجريمة
    14: "short_stories",  # قصص قصيرة
    # ── 2. تطوير الذات وعلم النفس ────────────────────────────────────
    15: "self-help",  # بناء العادات والإنتاجية
    16: "psychology",  # علم النفس والسلوك
    17: "interpersonal_relations",  # الذكاء العاطفي والعلاقات
    18: "biography",  # قصص النجاح والسير الذاتية
    # ── 3. العلوم الإسلامية ──────────────────────────────────────────
    19: "koran",  # القرآن الكريم وتفاسيره
    20: "islam",  # السيرة النبوية والتاريخ الإسلامي
    21: "hadith",  # الحديث النبوي وعلومه
    22: "islamic_law",  # الفقه والعقيدة
    23: "sufism",  # الرقائق وتزكية النفس
    # ── 4. العلوم الطبيعية والتطبيقية ────────────────────────────────
    24: "physics",  # الفيزياء والفلك
    25: "chemistry",  # الكيمياء
    26: "mathematics",  # الرياضيات والإحصاء
    27: "earth_sciences",  # علوم الأرض والبيئة
    28: "biology",  # الأحياء والوراثة
    # ── 5. التاريخ والجغرافيا ────────────────────────────────────────
    29: "world_history",  # تاريخ العالم والحضارات
    30: "islamic_empire",  # التاريخ العربي والإسلامي
    31: "geography",  # الجغرافيا والخرائط
    32: "history",  # أحداث غيرت مجرى التاريخ
    # ── 6. الاقتصاد والإدارة ─────────────────────────────────────────
    33: "finance",  # الوعي المالي والاستثمار
    34: "entrepreneurship",  # ريادة الأعمال والمشاريع الناشئة
    35: "leadership",  # الإدارة والقيادة
    36: "marketing",  # التسويق والمبيعات
    # ── 7. الطب والصحة ───────────────────────────────────────────────
    37: "medicine",  # الطب العام والأمراض
    38: "mental_health",  # الصحة النفسية
    39: "nutrition",  # التغذية واللياقة البدنية
    40: "first_aid",  # الإسعافات الأولية
    # ── 8. التكنولوجيا والحاسوب ──────────────────────────────────────
    41: "network_security",  # أمن المعلومات والشبكات
    42: "programming",  # البرمجة وهندسة البرمجيات
    43: "artificial_intelligence",  # الذكاء الاصطناعي وعلوم البيانات
    44: "operating_systems",  # أنظمة التشغيل والصيانة
    # ── 9. تعليم اللغات ──────────────────────────────────────────────
    45: "english_language",  # اللغة الإنجليزية
    46: "french_language",  # اللغات الأوروبية (ممثِّل)
    47: "japanese_language",  # اللغات الآسيوية (ممثِّل)
    48: "arabic_language",  # علوم اللغة العربية
}

# Pipeline tunables (match legacy defaults; override via constructor OR env).
# With 48 subjects, page_size×subjects books are enqueued per cycle, so the
# env override lets operators throttle (e.g. DISCOVERY_PAGE_SIZE=10) without a
# code change or redeploy.
_QUEUE_MAXSIZE: Final[int] = 200  # Backpressure point
_API_CONCURRENCY: Final[int] = 2  # Simultaneous OpenLibrary calls
_PAGE_SIZE: Final[int] = int(os.environ.get("DISCOVERY_PAGE_SIZE", "50"))  # Books per OpenLibrary page
_MIN_SCORE: Final[float] = float(os.environ.get("DISCOVERY_MIN_SCORE", "4.0"))  # Quality bar
_OFFSET_CACHE_TTL_SEC: Final[int] = 90 * 24 * 3600  # 90 days
_OFFSET_KEY_PREFIX: Final[str] = "discovery:offset"

# Discovery source tag — propagated onto every DailyQueueItem so
# operators can distinguish auto-discovered items from user requests.
_QUEUE_SOURCE_TAG: Final[str] = "daily_discovery"

# Retry policy for the post-insert daily-queue enqueue.  If enqueue keeps
# failing we roll the inserted book back instead of leaving an orphan (DD1).
_ENQUEUE_MAX_RETRIES: Final[int] = 3
_ENQUEUE_RETRY_DELAY_SEC: Final[float] = 1.0


# ══════════════════════════════════════════════════════════════════════════════
# Output DTO
# ══════════════════════════════════════════════════════════════════════════════


@dataclass(frozen=False, slots=True, kw_only=True)
class DiscoveryReport:
    """End-of-run summary returned by :meth:`RunDailyDiscoveryUseCase.execute`.

    Fields are mutable while the run is in progress; the use case
    freezes the values logically once :meth:`execute` returns.
    """

    started_at: object = field(default_factory=utc_now)
    subjects_processed: int = 0
    subjects_failed: int = 0
    books_discovered: int = 0  # passed scoring filter
    books_inserted: int = 0  # successfully added to books table
    books_skipped_duplicate: int = 0  # CONFLICT on book_hash
    queue_items_enqueued: int = 0  # successfully added to daily queue
    queue_items_skipped: int = 0  # CONFLICT on daily queue
    errors_by_subject: dict[str, str] = field(default_factory=dict)

    def merge_subject_error(self, subject: str, err: AppError | str) -> None:
        """Record a per-subject failure."""
        name = err.name if isinstance(err, AppError) else str(err)
        self.errors_by_subject[subject] = name
        self.subjects_failed += 1


# ══════════════════════════════════════════════════════════════════════════════
# Use Case
# ══════════════════════════════════════════════════════════════════════════════


class RunDailyDiscoveryUseCase:
    """Orchestrates the daily discovery Producer/Consumer pipeline.

    Construction
    ────────────
    * ``discovery``:      :class:`DiscoveryPort` — external catalogue source.
    * ``book_repo``:      :class:`BookRepo` — phantom-book insertion.
    * ``queue_repo``:     :class:`DailyQueueRepo` — harvest-queue insertion.
    * ``cache``:          :class:`CachePort` — offset persistence.
    * ``queue_maxsize``:  Backpressure size (default 200).
    * ``api_concurrency``: Simultaneous external calls (default 2).
    * ``page_size``:      Books per external page (default 50).
    * ``min_score``:      Quality threshold (default 4.0).

    Thread-safety
    ─────────────
    Stateless aside from injected ports.  One instance can be reused
    across many ``execute`` calls.  ``execute`` is NOT safe to call
    concurrently with itself on the same instance — the internal
    ``asyncio.Queue`` is created per-call but the offset cache keys
    are shared.
    """

    def __init__(
        self,
        *,
        tenant_id: TenantId,
        discovery: DiscoveryPort,
        book_repo: BookRepo,
        queue_repo: DailyQueueRepo,
        cache: CachePort,
        queue_maxsize: int = _QUEUE_MAXSIZE,
        api_concurrency: int = _API_CONCURRENCY,
        page_size: int = _PAGE_SIZE,
        min_score: float = _MIN_SCORE,
    ) -> None:
        """Inject the ports this discovery pipeline depends on."""
        self._tenant_id = tenant_id
        self._discovery = discovery
        self._book_repo = book_repo
        self._queue_repo = queue_repo
        self._cache = cache
        self._queue_maxsize = queue_maxsize
        self._api_concurrency = api_concurrency
        self._page_size = page_size
        self._min_score = min_score

    # ══════════════════════════════════════════════════════════════════════
    # execute()
    # ══════════════════════════════════════════════════════════════════════

    async def __call__(
        self,
        *,
        subjects_map: dict[int, str] | None = None,
    ) -> Result[DiscoveryReport, AppError]:
        """Run a complete discovery cycle for every (category, subject) pair.

        Parameters
        ----------
        ──────────
        subjects_map:
            Optional override of the default category → subject map.
            Useful for partial runs ("rediscover only physics") or
            adding new subjects without redeploying.

        Returns
        -------
        ───────
        ``Ok(DiscoveryReport)``
            Always — even when individual subjects fail.  Inspect
            ``report.errors_by_subject`` for per-subject diagnostics.

        ``Err(AppError)``
            Reserved for catastrophic infrastructure failures (e.g.
            both producers AND consumer raise).  Currently
            unreachable; callers handle the Ok branch only.

        """
        settings = get_settings()
        if settings.ENVIRONMENT == "production":
            logger.warning(
                "[DailyDiscovery] Skipped — ENVIRONMENT=production prevents scraper trigger "
                "(seed file with 2M+ rows must only run in non-production environments)"
            )
            return Ok(DiscoveryReport())

        active_subjects = subjects_map if subjects_map is not None else DEFAULT_SUBJECTS_MAP
        if not active_subjects:
            logger.warning("[DailyDiscovery] empty subjects map — nothing to do")
            return Ok(DiscoveryReport())

        report = DiscoveryReport()
        queue: asyncio.Queue[DiscoveredBook | None] = asyncio.Queue(
            maxsize=self._queue_maxsize,
        )
        semaphore = asyncio.Semaphore(self._api_concurrency)

        logger.info(
            "[DailyDiscovery] starting pipeline — %d subject(s), "
            "queue_max=%d, api_concurrency=%d, page_size=%d, min_score=%.1f",
            len(active_subjects),
            self._queue_maxsize,
            self._api_concurrency,
            self._page_size,
            self._min_score,
        )

        # ── Spin up the single consumer ───────────────────────────────────
        consumer_task = asyncio.create_task(
            self._consumer_loop(queue, report),
            name="discovery_consumer",
        )

        # ── Spin up one producer per subject ──────────────────────────────
        producer_tasks: list[asyncio.Task[None]] = []
        for category_id, subject in active_subjects.items():
            task = asyncio.create_task(
                self._producer_for_subject(
                    subject=subject,
                    category_id=category_id,
                    queue=queue,
                    semaphore=semaphore,
                    report=report,
                ),
                name=f"discovery_producer_{subject}",
            )
            producer_tasks.append(task)

        # ── Wait for all producers to finish (errors absorbed per-subject) ─
        await asyncio.gather(*producer_tasks, return_exceptions=True)

        # ── Drain remaining queue items and shut down the consumer ────────
        await queue.join()  # wait until consumer marks all done
        await queue.put(None)  # poison pill
        try:
            await asyncio.wait_for(consumer_task, timeout=30.0)
        except TimeoutError:
            logger.error(
                "[DailyDiscovery] consumer did not exit within 30s — cancelling",
            )
            consumer_task.cancel()
            try:
                await consumer_task
            except (asyncio.CancelledError, Exception) as exc:
                logger.warning("[DailyDiscovery] consumer raised %s", exc)

        logger.info(
            "[DailyDiscovery] pipeline complete — discovered=%d inserted=%d "
            "enqueued=%d skipped_dup=%d failed_subjects=%d errors=%s",
            report.books_discovered,
            report.books_inserted,
            report.queue_items_enqueued,
            report.books_skipped_duplicate,
            report.subjects_failed,
            report.errors_by_subject,
        )
        return Ok(report)

    # ══════════════════════════════════════════════════════════════════════
    # Producer
    # ══════════════════════════════════════════════════════════════════════

    async def _producer_for_subject(
        self,
        *,
        subject: str,
        category_id: int,
        queue: asyncio.Queue[DiscoveredBook | None],
        semaphore: asyncio.Semaphore,
        report: DiscoveryReport,
    ) -> None:
        """Fetch one page of *subject*, push books to *queue*, update offset.

        Wrapped in a try/except so a per-subject failure is recorded
        on the report instead of killing the producer pool.
        """
        try:
            current_offset = await self._read_offset(subject)
            logger.debug(
                "[DailyDiscovery:%s] starting from offset=%d",
                subject,
                current_offset,
            )

            async with semaphore:
                result = await self._discovery.discover_subject(
                    subject=subject,
                    category_id=category_id,
                    limit=self._page_size,
                    offset=current_offset,
                    min_score=self._min_score,
                )

            if result.is_err():
                err = result.unwrap_err()
                logger.warning(
                    "[DailyDiscovery:%s] discover_subject returned Err(%s)",
                    subject,
                    err.name,
                )
                report.merge_subject_error(subject, err)
                return

            discovered = result.unwrap()
            if not discovered:
                logger.info("[DailyDiscovery:%s] end of catalogue — 0 results", subject)
                report.subjects_processed += 1
                return

            # Push every discovered book onto the queue.  This BLOCKS when
            # the queue is full — that is the backpressure guarantee.
            for book in discovered:
                await queue.put(book)
                report.books_discovered += 1

            # Advance offset only after successful push (avoids gaps on failure).
            new_offset = current_offset + self._page_size
            await self._write_offset(subject, new_offset)
            logger.info(
                "[DailyDiscovery:%s] queued=%d new_offset=%d",
                subject,
                len(discovered),
                new_offset,
            )
            report.subjects_processed += 1

        except Exception as exc:
            logger.error(
                "[DailyDiscovery:%s] producer crashed: %s",
                subject,
                exc,
                exc_info=True,
            )
            report.merge_subject_error(subject, str(exc))

    # ══════════════════════════════════════════════════════════════════════
    # Consumer
    # ══════════════════════════════════════════════════════════════════════

    async def _consumer_loop(
        self,
        queue: asyncio.Queue[DiscoveredBook | None],
        report: DiscoveryReport,
    ) -> None:
        """Drain *queue* until the poison pill arrives, inserting each book.

        Per-book failures are logged but do NOT abort the loop.  The
        consumer always reaches the poison pill so the producer pool
        can shut down cleanly.
        """
        logger.info("[DailyDiscovery:consumer] started")
        try:
            while True:
                item = await queue.get()
                if item is None:
                    queue.task_done()
                    logger.info("[DailyDiscovery:consumer] poison pill received — exiting")
                    return
                try:
                    await self._persist_one(item, report)
                except Exception as exc:
                    logger.error(
                        "[DailyDiscovery:consumer] persist failed for title=%r: %s",
                        item.title[:60],
                        exc,
                        exc_info=True,
                    )
                finally:
                    queue.task_done()
        except asyncio.CancelledError:
            logger.info("[DailyDiscovery:consumer] cancelled")
            raise

    async def _persist_one(
        self,
        book: DiscoveredBook,
        report: DiscoveryReport,
    ) -> None:
        """Insert one discovered book + enqueue a daily-queue item.

        Both operations are idempotent at the storage layer:
          * ``books.book_hash`` is UNIQUE — re-adding the same
            (title, author) returns ``Err(CONFLICT)``.
          * ``daily_download_queue`` has a partial UNIQUE on book_id for
            non-terminal statuses — re-enqueueing is also a conflict.

        Conflicts are silently counted and do NOT propagate.
        """
        # ── 1) Construct & insert the phantom Book ────────────────────────
        book_hash = generate_book_hash(book.title, book.author)

        # The first language hint, lowercased — populates the description
        # so operators can audit the source language at a glance.
        lang_hint = book.languages[0].lower() if book.languages else "n/a"
        description = f"كتاب مرشّح للأرشفة الآلية من {book.subject} (score: {book.score:.1f}, lang: {lang_hint})."

        phantom = Book(
            id=BookId(0),  # DB allocates
            tenant_id=self._tenant_id,
            title=book.title,
            author=book.author,
            description=description,
            tags="",
            pub_year=book.pub_year,
            category_id=book.category_id,
            file_id=None,
            file_unique_id=None,
            file_size_mb=0.0,
            book_hash=book_hash,
            work_key=book.work_key,
            source_url=(f"https://openlibrary.org{book.work_key}" if book.work_key else None),
            views=0,
            downloads=0,
            added_at=utc_now(),
        )

        add_result = await self._book_repo.add(phantom)
        if add_result.is_err():
            err = add_result.unwrap_err()
            if err == AppError.CONFLICT:
                report.books_skipped_duplicate += 1
                logger.debug(
                    "[DailyDiscovery:consumer] dup book — skipping enqueue: %s",
                    book.title[:60],
                )
                return
            logger.warning(
                "[DailyDiscovery:consumer] BookRepo.add Err(%s) for title=%r",
                err.name,
                book.title[:60],
            )
            return

        book_id = add_result.unwrap()
        report.books_inserted += 1

        # ── 2) Enqueue a DailyQueueItem so the harvest worker picks it up ─
        # Transient enqueue failures are retried a few times; if they never
        # land we roll the book back so it does not linger as an orphan that
        # consumes a book_hash slot (DD1).
        queue_item = DailyQueueItem(
            id=QueueId(str(uuid.uuid4())),
            tenant_id=self._tenant_id,
            book_id=book_id,
            source=_QUEUE_SOURCE_TAG,
            status=RequestStatus.QUEUED,
            title=book.title,
            author=book.author,
        )

        enq_result: Result[None, AppError]
        for attempt in range(1, _ENQUEUE_MAX_RETRIES + 1):
            enq_result = await self._queue_repo.enqueue(queue_item)
            if enq_result.is_ok():
                break
            err = enq_result.unwrap_err()
            if err == AppError.CONFLICT:
                # A pending queue item already exists — this is NOT a failure.
                report.queue_items_skipped += 1
                return
            if attempt < _ENQUEUE_MAX_RETRIES:
                logger.warning(
                    "[DailyDiscovery:consumer] enqueue attempt %d/%d failed (%s) — retrying book_id=%d",
                    attempt,
                    _ENQUEUE_MAX_RETRIES,
                    err.name,
                    int(book_id),
                )
                await asyncio.sleep(_ENQUEUE_RETRY_DELAY_SEC * attempt)

        if enq_result.is_err():
            # Roll back the orphaned phantom book so it can be re-discovered.
            logger.warning(
                "[DailyDiscovery:consumer] enqueue permanently failed (%s) — deleting orphaned book_id=%d title=%r",
                enq_result.unwrap_err().name,
                int(book_id),
                book.title[:60],
            )
            del_result = await self._book_repo.delete(int(book_id))
            if del_result.is_ok():
                report.books_inserted -= 1
            return

        report.queue_items_enqueued += 1
        logger.info(
            "[DailyDiscovery:consumer] ✓ enqueued book_id=%d title=%r score=%.1f",
            int(book_id),
            book.title[:60],
            book.score,
        )

    # ══════════════════════════════════════════════════════════════════════
    # Offset state (via CachePort)
    # ══════════════════════════════════════════════════════════════════════

    async def _read_offset(self, subject: str) -> int:
        """Read the persisted offset for *subject*; defaults to 0 on miss."""
        key = f"{_OFFSET_KEY_PREFIX}:{subject}"
        result = await self._cache.get(key)
        if result.is_err():
            logger.warning(
                "[DailyDiscovery:%s] cache.get Err(%s) — starting at offset 0",
                subject,
                result.unwrap_err().name,
            )
            return 0
        raw = result.unwrap()
        if raw is None:
            return 0
        try:
            return max(0, int(raw))
        except (ValueError, TypeError):
            logger.warning(
                "[DailyDiscovery:%s] non-integer offset cache value %r — resetting to 0",
                subject,
                raw,
            )
            return 0

    async def _write_offset(self, subject: str, new_offset: int) -> None:
        """Persist the new offset for *subject* with a 90-day TTL."""
        key = f"{_OFFSET_KEY_PREFIX}:{subject}"
        result = await self._cache.set(
            key,
            str(int(new_offset)),
            ttl_seconds=_OFFSET_CACHE_TTL_SEC,
        )
        if result.is_err():
            # Non-fatal — next run will fetch the same offset (re-discovery
            # is idempotent thanks to book_hash UNIQUE).
            logger.warning(
                "[DailyDiscovery:%s] cache.set Err(%s) — offset NOT persisted",
                subject,
                result.unwrap_err().name,
            )
