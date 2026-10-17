"""Background Harvest Worker Daemon.

entrypoints/worker_main.py
──────────────────────────────────────────────────────────────────────────────
Canonical Bayan background worker — processes harvest queue items, runs daily
discovery, and executes auth background jobs (purge, refresh, session cleanup).
Uses PostgreSQL LISTEN/NOTIFY for prompt wake-up on new queue items.

Usage
    python -m entrypoints.worker_main
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import sys
from collections.abc import Awaitable, Callable
from functools import partial

import aiohttp.web
from sqlalchemy import text

from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.daily_queue_repo import DailyQueueRepo
from application.ports.repositories.reader_repo import ReaderRepo
from application.ports.repositories.session_repo import SessionRepo
from application.use_cases.auth.purge_expired_accounts_use_case import (
    PurgeExpiredAccountsUseCase,
)
from application.use_cases.auth.refresh_provider_data_use_case import (
    RefreshProviderDataUseCase,
)
from application.use_cases.harvest_book_use_case import HarvestBookInput, HarvestBookUseCase
from application.use_cases.monitoring.evaluate_monitoring_rules_use_case import (
    EvaluateMonitoringRulesUseCase,
)
from application.use_cases.run_daily_discovery_use_case import RunDailyDiscoveryUseCase
from domain.entities.book_request import RequestStatus
from domain.entities.daily_queue_item import DailyQueueItem
from entrypoints._lifecycle import install_signal_handlers, setup_basic_logging
from infrastructure.bootstrap import (
    FakeBot,
    setup_dependencies,
    teardown_worker_dependencies,
)
from infrastructure.database.engine import get_async_engine
from infrastructure.jobs.account_purge_job import run_account_purge_loop
from infrastructure.jobs.content_extraction_job import run_content_extraction_loop
from infrastructure.jobs.monitoring_evaluator_job import run_monitoring_evaluator_loop
from infrastructure.jobs.provider_refresh_job import run_provider_refresh_loop
from infrastructure.jobs.session_cleanup_job import run_session_cleanup_loop
from shared.result import Err, Ok
from shared.sentry import init_sentry as sentry_init
from shared.sentry import sentry_shutdown
from shared.telemetry import init_telemetry, shutdown_telemetry
from shared.tracing import get_tracer, span

logger = logging.getLogger("bayan.worker")

_WORKER_TRACER = get_tracer("bayan.worker")

WORKER_ID: str = os.environ.get("WORKER_ID", "")[:8] or "default"

_HEALTH_PORT = int(os.environ.get("WORKER_HEALTH_PORT", "9090"))
_HEALTH_HOST = os.environ.get("WORKER_HEALTH_HOST", "0.0.0.0")

_IDLE_SLEEP: float = float(os.environ.get("IDLE_SLEEP_SECONDS", "10"))
_ERROR_SLEEP: float = float(os.environ.get("ERROR_SLEEP_SECONDS", "30"))
_BATCH_SIZE: int = int(os.environ.get("WORKER_BATCH_SIZE", "10"))

_AUTH_PURGE_ENABLED: bool = os.environ.get("AUTH_PURGE_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on")
_AUTH_REFRESH_ENABLED: bool = os.environ.get("AUTH_REFRESH_ENABLED", "true").strip().lower() in (
    "1",
    "true",
    "yes",
    "on",
)
_AUTH_SESSION_CLEANUP_ENABLED: bool = os.environ.get("AUTH_SESSION_CLEANUP_ENABLED", "true").strip().lower() in (
    "1",
    "true",
    "yes",
    "on",
)

_MONITORING_EVALUATOR_ENABLED: bool = os.environ.get("MONITORING_EVALUATOR_ENABLED", "true").strip().lower() in (
    "1",
    "true",
    "yes",
    "on",
)

_DISCOVERY_ENABLED: bool = os.environ.get("DISCOVERY_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on")
_DISCOVERY_INTERVAL_HOURS: float = float(os.environ.get("DISCOVERY_INTERVAL_HOURS", "24"))
_DISCOVERY_INITIAL_DELAY_SECONDS: float = float(os.environ.get("DISCOVERY_INITIAL_DELAY_SECONDS", "60"))

_BACKUP_ENABLED: bool = os.environ.get("BACKUP_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on")
_BACKUP_INTERVAL_HOURS: int = int(os.environ.get("BACKUP_INTERVAL_HOURS", "6"))
_BACKUP_DIR: str = os.environ.get("BACKUP_DIR", "./data/backups")
_BACKUP_RETENTION_DAYS: int = int(os.environ.get("BACKUP_RETENTION_DAYS", "30"))
_BACKUP_MAX_COUNT: int = int(os.environ.get("BACKUP_MAX_COUNT", "10"))

_shutdown_event: asyncio.Event | None = None
_queue_notify_event: asyncio.Event | None = None
_NOTIFY_CHANNEL: str = "new_queue_item"


async def _listen_for_queue_notifications(dsn: str) -> None:
    """Open a raw connection that LISTENs on the queue channel.

    Uses the SQLAlchemy engine to obtain an asyncpg raw connection for
    PostgreSQL LISTEN/NOTIFY.  SQLAlchemy does not expose a native NOTIFY
    API, so we reach into the underlying asyncpg connection.
    """
    global _queue_notify_event
    _queue_notify_event = asyncio.Event()

    engine = get_async_engine()  # type: ignore[no-untyped-call]
    try:
        async with engine.connect() as conn:
            raw = await conn.get_raw_connection()
            # ``raw.dbapi_connection`` is SQLAlchemy's ``AsyncAdapt_asyncpg_connection``
            # adapter, which does NOT expose ``add_listener``.  The real asyncpg
            # ``Connection`` (which does) lives one level deeper at
            # ``.driver_connection``.  Reaching for the adapter made LISTEN always
            # fail, so the loop exited and was restarted every 30s.
            dbapi_connection = raw.dbapi_connection
            pg_conn = getattr(dbapi_connection, "driver_connection", dbapi_connection)
            await pg_conn.add_listener(_NOTIFY_CHANNEL, _on_queue_notification)
            logger.info("[Worker] Listening for queue notifications on channel '%s'.", _NOTIFY_CHANNEL)

            while not _shutdown_is_set():
                await asyncio.sleep(1)
    except Exception as exc:
        logger.warning(
            "[Worker] Could not set up LISTEN/%s — will rely on polling only: %s",
            _NOTIFY_CHANNEL,
            exc,
        )


def _on_queue_notification(connection: object, pid: int, channel: str, payload: str) -> None:
    """Callback invoked by asyncpg when a NOTIFY is received."""
    if _queue_notify_event is not None and not _shutdown_is_set():
        _queue_notify_event.set()


def _shutdown_is_set() -> bool:
    return _shutdown_event is not None and _shutdown_event.is_set()


async def _process_one_item(
    item: DailyQueueItem,
    harvest_uc: HarvestBookUseCase,
    queue_repo: DailyQueueRepo,
    book_repo: BookRepo,
) -> None:
    book_id = item.book_id
    source = item.source
    queue_id = item.id

    with span(
        _WORKER_TRACER,
        f"harvest.{source}" if source else "harvest.unknown",
        {
            "queue_id": str(queue_id),
            "book_id": str(book_id) if book_id else "",
            "source": source or "",
            "title": (getattr(item, "title", "") or "")[:100],
        },
    ) as s:
        logger.info(
            "[Worker] ── Processing queue_id=%s  book_id=%s  source=%s  title=%s ──",
            str(queue_id),
            book_id,
            source,
            getattr(item, "title", "")[:50],
        )

        title = getattr(item, "title", "")
        author = getattr(item, "author", "غير معروف")

        if not title:
            if book_id is None:
                logger.error(
                    "[Worker] No title and no book_id for queue_id=%s — cannot harvest free-form request without a title",
                    str(queue_id),
                )
                s.set_attribute("harvest.status", "failed_no_title")
                try:
                    await queue_repo.mark_status(queue_id, RequestStatus.FAILED)
                except Exception as exc:
                    logger.error("[Worker] Could not mark queue_id=%s as FAILED: %s", str(queue_id), exc, exc_info=True)
                return
            book_result = await book_repo.get_by_id(book_id)
            if isinstance(book_result, Ok):
                book = book_result.unwrap()
                title = book.title
                author = book.author or "غير معروف"
                logger.info("[Worker] Retrieved title/author from books table as fallback")
            else:
                logger.error("[Worker] No title in queue item and book not found in books for book_id=%s", book_id)
                s.set_attribute("harvest.status", "failed_no_book")
                try:
                    await queue_repo.mark_status(queue_id, RequestStatus.FAILED)
                except Exception as exc:
                    logger.error("[Worker] Could not mark queue_id=%s as FAILED: %s", str(queue_id), exc, exc_info=True)
                return

        input_dto = HarvestBookInput(
            queue_item=item,
            book_title=title,
            book_author=author,
        )

        try:
            harvest_result = await harvest_uc(input_dto)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception(
                "[Worker] Harvest raised an UNEXPECTED exception queue_id=%s  book_id=%s: %s",
                str(queue_id),
                book_id,
                exc,
            )
            s.set_attribute("harvest.status", "exception")
            s.record_exception(exc)
            try:
                await queue_repo.increment_retries(queue_id)
            except Exception as retry_exc:
                logger.error(
                    "[Worker] Could not increment retries for queue_id=%s after crash: %s",
                    str(queue_id),
                    retry_exc,
                    exc_info=True,
                )
            return

        if isinstance(harvest_result, Err):
            logger.warning(
                "[Worker] Harvest FAILED  queue_id=%s  book_id=%s: %s",
                str(queue_id),
                book_id,
                harvest_result.unwrap_err(),
            )
            s.set_attribute("harvest.status", "failed")
            s.set_attribute("harvest.error", harvest_result.unwrap_err().name)
            return

        logger.info("[Worker] ✓ Harvest SUCCESS  queue_id=%s  book_id=%s", str(queue_id), book_id)
        s.set_attribute("harvest.status", "success")


async def _run_worker_loop(
    harvest_uc: HarvestBookUseCase,
    queue_repo: DailyQueueRepo,
    book_repo: BookRepo,
) -> None:
    logger.info(
        "[Worker] Loop started  (idle_sleep=%.0fs  error_sleep=%.0fs  batch=%d).",
        _IDLE_SLEEP,
        _ERROR_SLEEP,
        _BATCH_SIZE,
    )

    consecutive_errors: int = 0
    items_processed: int = 0
    items_failed: int = 0

    while not _shutdown_is_set():
        try:
            batch_result = await queue_repo.get_next_batch(limit=_BATCH_SIZE)

            if not isinstance(batch_result, Ok):
                logger.error("[Worker] queue_repo.get_next_batch() returned Err: %s", batch_result.unwrap_err())
                await _interruptible_sleep(_IDLE_SLEEP)
                continue

            batch = batch_result.unwrap()

            if not batch:
                logger.debug(
                    "[Worker] Queue empty — sleeping %.0fs  (total processed=%d  failed=%d).",
                    _IDLE_SLEEP,
                    items_processed,
                    items_failed,
                )
                await _interruptible_idle_sleep(_IDLE_SLEEP)
                continue

            async def _safe_process(item: DailyQueueItem) -> bool:
                if _shutdown_is_set():
                    return False
                try:
                    await _process_one_item(item, harvest_uc, queue_repo, book_repo)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    queue_id = item.id
                    logger.error(
                        "[Worker] Item process raised UNEXPECTED exception queue_id=%s book_id=%s: %s",
                        str(queue_id),
                        item.book_id,
                        exc,
                        exc_info=True,
                    )
                    try:
                        await queue_repo.increment_retries(queue_id)
                    except Exception as retry_exc:
                        logger.error(
                            "[Worker] Could not increment retries for queue_id=%s after crash: %s",
                            str(queue_id),
                            retry_exc,
                            exc_info=True,
                        )
                    return False
                return True

            results = await asyncio.gather(*[_safe_process(item) for item in batch])
            items_processed += sum(1 for r in results if r)

            consecutive_errors = 0

        except asyncio.CancelledError:
            logger.info("[Worker] Loop task cancelled — exiting.")
            raise
        except Exception as exc:
            consecutive_errors += 1
            log_fn = logger.critical if consecutive_errors >= 5 else logger.error
            log_fn(
                "[Worker] Unexpected error (occurrence #%d) — sleeping %.0fs: %s",
                consecutive_errors,
                _ERROR_SLEEP,
                exc,
                exc_info=True,
            )
            items_failed += 1
            await _interruptible_sleep(_ERROR_SLEEP)

    logger.info("[Worker] Loop exited cleanly  (processed=%d  failed=%d).", items_processed, items_failed)


async def _interruptible_sleep(seconds: float) -> None:
    if _shutdown_event is None:
        await asyncio.sleep(seconds)
        return
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(_shutdown_event.wait(), timeout=seconds)


async def _supervise(name: str, factory: Callable[[], Awaitable[None]]) -> None:
    """Run a background loop, restarting it after an unexpected exit or crash.

    Without this, any loop that raises while shutdown has not been requested
    propagates through ``asyncio.gather`` in :func:`main`, where the top-level
    handler logs and returns — so the worker exits with status 0 and the
    supervisor sees a *clean* stop (a silent outage). Keeping each loop
    supervised lets one faulty loop self-heal instead of killing the process.
    """
    while not _shutdown_is_set():
        try:
            await factory()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.critical("[Worker] Loop '%s' crashed: %s", name, exc, exc_info=True)
        if _shutdown_is_set():
            return
        logger.error(
            "[Worker] Loop '%s' exited unexpectedly — restarting in %.0fs.",
            name,
            _ERROR_SLEEP,
        )
        await _interruptible_sleep(_ERROR_SLEEP)


async def _interruptible_idle_sleep(seconds: float) -> None:
    """Idle for *seconds*, waking early on shutdown or a queue notification.

    Earlier this wrapped each ``event.wait()`` in its own
    ``asyncio.wait_for`` task.  When neither event fired, both tasks raised
    ``TimeoutError`` *inside a detached task* whose result nobody awaited, so
    asyncio logged ``Task exception was never retrieved`` every idle cycle
    (~10 s in production).  We now race the raw ``wait()`` coroutines with an
    ``asyncio.wait`` timeout and always reap both tasks in ``finally``.
    """
    if _queue_notify_event is None or _shutdown_event is None:
        await _interruptible_sleep(seconds)
        return

    shutdown_task = asyncio.create_task(_shutdown_event.wait())
    notify_task = asyncio.create_task(_queue_notify_event.wait())

    try:
        await asyncio.wait(
            {shutdown_task, notify_task},
            timeout=seconds,
            return_when=asyncio.FIRST_COMPLETED,
        )
    finally:
        for task in (shutdown_task, notify_task):
            if not task.done():
                task.cancel()
        # Retrieve results/exceptions (incl. CancelledError) so nothing is
        # ever reported as "Task exception was never retrieved".
        await asyncio.gather(shutdown_task, notify_task, return_exceptions=True)

    _queue_notify_event.clear()


async def _run_discovery_loop(discovery_uc: RunDailyDiscoveryUseCase) -> None:
    interval_seconds = max(60.0, _DISCOVERY_INTERVAL_HOURS * 3600.0)
    logger.info(
        "[Discovery] Loop started (interval=%.1fh, initial_delay=%.0fs).",
        _DISCOVERY_INTERVAL_HOURS,
        _DISCOVERY_INITIAL_DELAY_SECONDS,
    )

    await _interruptible_sleep(_DISCOVERY_INITIAL_DELAY_SECONDS)

    while not _shutdown_is_set():
        with span(_WORKER_TRACER, "discovery.cycle") as s:
            try:
                logger.info("[Discovery] ▶ starting discovery cycle …")
                result = await discovery_uc()
                if isinstance(result, Ok):
                    report = result.unwrap()
                    s.set_attribute("discovery.books_discovered", report.books_discovered)
                    s.set_attribute("discovery.books_inserted", report.books_inserted)
                    s.set_attribute("discovery.queue_items_enqueued", report.queue_items_enqueued)
                    logger.info(
                        "[Discovery] ✓ cycle complete — discovered=%d inserted=%d enqueued=%d skipped_dup=%d failed_subjects=%d",
                        report.books_discovered,
                        report.books_inserted,
                        report.queue_items_enqueued,
                        report.books_skipped_duplicate,
                        report.subjects_failed,
                    )
                else:
                    logger.error("[Discovery] cycle returned Err: %s", result.unwrap_err())
                    s.set_attribute("discovery.error", str(result.unwrap_err()))

            except asyncio.CancelledError:
                logger.info("[Discovery] Loop task cancelled — exiting.")
                raise
            except Exception as exc:
                logger.error("[Discovery] Unexpected error in cycle: %s", exc, exc_info=True)
                s.set_attribute("discovery.error", str(exc))
                s.record_exception(exc)

        await _interruptible_sleep(interval_seconds)

    logger.info("[Discovery] Loop exited cleanly.")


async def _run_backup_loop() -> None:
    """Background loop for automated database backups."""
    from infrastructure.adapters.backup_adapter import BackupAdapter

    dsn = os.environ.get("DATABASE_URL", "")
    if not dsn:
        logger.warning("[Backup] DATABASE_URL not set — backup loop disabled.")
        return

    adapter = BackupAdapter(
        backup_dir=_BACKUP_DIR,
        database_url=dsn,
        retention_days=_BACKUP_RETENTION_DAYS,
    )
    logger.info(
        "[Backup] Loop started (interval=%dh, retention=%dd, max=%d).",
        _BACKUP_INTERVAL_HOURS,
        _BACKUP_RETENTION_DAYS,
        _BACKUP_MAX_COUNT,
    )

    while not _shutdown_is_set():
        with span(_WORKER_TRACER, "backup.cycle") as s:
            try:
                backup_path = await adapter.create_backup()

                # Validate the freshly created dump; a truncated/corrupt archive
                # is useless for restore, so prune it before it rotates in.
                if not await adapter.verify_backup(backup_path):
                    logger.error("[Backup] Pruning invalid backup: %s", backup_path.name)
                    if backup_path.exists():
                        backup_path.unlink()
                    raise RuntimeError(f"Backup failed integrity check: {backup_path.name}")

                await adapter.cleanup_old_backups()
                s.set_attribute("backup.status", "success")

                backups = adapter.list_backups()
                if len(backups) > _BACKUP_MAX_COUNT:
                    for old_backup in backups[_BACKUP_MAX_COUNT:]:
                        old_path = adapter.backup_dir / old_backup["name"]
                        if old_path.exists():
                            old_path.unlink()
                            logger.info("[Backup] Removed excess backup: %s", old_backup["name"])

            except asyncio.CancelledError:
                logger.info("[Backup] Loop task cancelled — exiting.")
                raise
            except Exception as exc:
                logger.error("[Backup] Scheduled backup failed: %s", exc, exc_info=True)
                s.set_attribute("backup.status", "failed")
                s.set_attribute("backup.error", str(exc))
                s.record_exception(exc)

        await _interruptible_sleep(_BACKUP_INTERVAL_HOURS * 3600)

    logger.info("[Backup] Loop exited cleanly.")


# ── Health server ──────────────────────────────────────────────────────────────


async def _health_handler(request: aiohttp.web.Request) -> aiohttp.web.Response:
    """Liveness + readiness probe with per-dependency timeout.

    Returns 200 when DB and Redis are reachable; 503 otherwise.
    """
    container: FakeBot | None = request.app.get("container")
    if container is None:
        return aiohttp.web.json_response(
            {"status": "unhealthy", "error": "container not in app context"},
            status=503,
        )

    checks: dict[str, object] = {}
    healthy = True

    try:
        from infrastructure.database.engine import get_async_session_factory

        factory = get_async_session_factory()
        async with factory() as session:
            await asyncio.wait_for(
                session.execute(text("SELECT 1")),
                timeout=5.0,
            )
        checks["database"] = "ok"
    except TimeoutError:
        checks["database"] = "timeout"
        healthy = False
    except Exception as e:
        checks["database"] = f"error: {type(e).__name__}"
        healthy = False

    try:
        from redis.asyncio import Redis as _RedisType

        redis_client: _RedisType = container.resolve(_RedisType)
        await asyncio.wait_for(redis_client.ping(), timeout=5.0)
        checks["redis"] = "ok"
    except TimeoutError:
        checks["redis"] = "timeout"
        healthy = False
    except Exception as e:
        checks["redis"] = f"error: {type(e).__name__}"
        healthy = False

    if not healthy:
        logger.warning("[Worker Health] Check failed: %s", checks)

    return aiohttp.web.json_response(
        {
            "status": "ok" if healthy else "unhealthy",
            "service": "bayan-worker",
            "worker_id": WORKER_ID,
            "checks": checks,
        },
        status=200 if healthy else 503,
    )


async def _run_health_server(container: FakeBot | None = None) -> None:
    """Run the health HTTP server until shutdown."""
    from entrypoints._lifecycle import interruptible_sleep as _isleep

    app = aiohttp.web.Application()
    app["container"] = container
    app.router.add_get("/health", _health_handler)
    app.router.add_get("/", _health_handler)
    runner = aiohttp.web.AppRunner(app, access_log=None, handle_signals=False)
    await runner.setup()
    site = aiohttp.web.TCPSite(
        runner,
        host=_HEALTH_HOST,
        port=_HEALTH_PORT,
        shutdown_timeout=5.0,
    )
    await site.start()
    logger.info(
        "[Worker Health] Listening on http://%s:%d/health",
        _HEALTH_HOST,
        _HEALTH_PORT,
    )
    while not _shutdown_is_set():
        await _isleep(1.0, None)
    await runner.cleanup()
    logger.info("[Worker Health] Stopped.")


async def main() -> None:
    """Wire dependencies, run harvest loop + optional discovery + auth jobs."""
    setup_basic_logging()
    logger.info("═══════════════════════════════════════════")
    logger.info("  Worker — starting up  id=%s", WORKER_ID)
    logger.info("═══════════════════════════════════════════")

    init_telemetry(service_name="bayan-worker")
    sentry_init(service_name="bayan-worker")
    global _shutdown_event
    _shutdown_event = asyncio.Event()
    install_signal_handlers(_shutdown_event)

    container = FakeBot()

    try:
        await setup_dependencies(container)
    except Exception as exc:
        logger.critical("[Worker] Dependency wiring failed — cannot start: %s", exc, exc_info=True)
        sys.exit(1)

    harvest_uc: HarvestBookUseCase = container.resolve(HarvestBookUseCase)
    queue_repo: DailyQueueRepo = container.resolve(DailyQueueRepo)  # type: ignore[type-abstract]
    book_repo: BookRepo = container.resolve(BookRepo)  # type: ignore[type-abstract]

    logger.info("[Worker] Dependencies ready: HarvestBookUseCase=%r  DailyQueueRepo=%r", harvest_uc, queue_repo)

    # Content extraction dependencies (always enabled)
    reader_repo: ReaderRepo | None = None
    file_storage = None
    try:
        from application.ports.external.file_storage_port import FileStoragePort

        reader_repo = container.resolve(ReaderRepo)  # type: ignore[type-abstract]
        file_storage = container.resolve(FileStoragePort)  # type: ignore[type-abstract]
        logger.info("[Worker] Content extraction ENABLED — reader_repo and file_storage resolved.")
    except Exception as exc:
        logger.warning("[Worker] Content extraction not available (ReaderRepo/FileStoragePort not wired): %s", exc)

    discovery_uc: RunDailyDiscoveryUseCase | None = None
    if _DISCOVERY_ENABLED:
        try:
            discovery_uc = container.resolve(RunDailyDiscoveryUseCase)
        except Exception as exc:
            logger.error(
                "[Worker] DISCOVERY_ENABLED=true but RunDailyDiscoveryUseCase is not wired: %s — continuing harvest-only.",
                exc,
            )

    purge_uc: PurgeExpiredAccountsUseCase | None = None
    if _AUTH_PURGE_ENABLED:
        try:
            purge_uc = container.resolve(PurgeExpiredAccountsUseCase)
        except Exception as exc:
            logger.error("[Worker] AUTH_PURGE_ENABLED=true but PurgeExpiredAccountsUseCase not wired: %s", exc)

    refresh_uc: RefreshProviderDataUseCase | None = None
    if _AUTH_REFRESH_ENABLED:
        try:
            refresh_uc = container.resolve(RefreshProviderDataUseCase)
        except Exception as exc:
            logger.error("[Worker] AUTH_REFRESH_ENABLED=true but RefreshProviderDataUseCase not wired: %s", exc)

    session_repo: SessionRepo | None = None
    if _AUTH_SESSION_CLEANUP_ENABLED:
        try:
            session_repo = container.resolve(SessionRepo)  # type: ignore[type-abstract]
        except Exception as exc:
            logger.error("[Worker] AUTH_SESSION_CLEANUP_ENABLED=true but SessionRepo not wired: %s", exc)

    dsn = os.environ.get("DATABASE_URL", "")

    try:
        # Each loop is registered as a *factory* so the supervisor can restart
        # it if it dies; a coroutine object can only be awaited once.
        loop_specs: list[tuple[str, Callable[[], Awaitable[None]]]] = [
            ("harvest", partial(_run_worker_loop, harvest_uc, queue_repo, book_repo)),
            ("queue-notify", partial(_listen_for_queue_notifications, dsn)),
            ("health", partial(_run_health_server, container)),
        ]

        if discovery_uc is not None:
            logger.info("[Worker] Daily Discovery ENABLED — scheduling discovery loop.")
            loop_specs.append(("discovery", partial(_run_discovery_loop, discovery_uc)))

        if purge_uc is not None:
            logger.info("[Worker] Account purge ENABLED — scheduling purge loop.")
            loop_specs.append(
                ("account-purge", partial(run_account_purge_loop, purge_uc, shutdown_event=_shutdown_event))
            )

        if refresh_uc is not None:
            logger.info("[Worker] Provider refresh ENABLED — scheduling refresh loop.")
            loop_specs.append(
                ("provider-refresh", partial(run_provider_refresh_loop, refresh_uc, shutdown_event=_shutdown_event))
            )

        if session_repo is not None:
            logger.info("[Worker] Session cleanup ENABLED — scheduling cleanup loop.")
            loop_specs.append(
                ("session-cleanup", partial(run_session_cleanup_loop, session_repo, shutdown_event=_shutdown_event))
            )

        monitoring_uc: EvaluateMonitoringRulesUseCase | None = None
        if _MONITORING_EVALUATOR_ENABLED:
            try:
                monitoring_uc = container.resolve(EvaluateMonitoringRulesUseCase)
            except Exception as exc:
                logger.error(
                    "[Worker] MONITORING_EVALUATOR_ENABLED=true but EvaluateMonitoringRulesUseCase not wired: %s",
                    exc,
                )

        if monitoring_uc is not None:
            logger.info("[Worker] Monitoring evaluator ENABLED — scheduling monitoring loop.")
            loop_specs.append(
                ("monitoring", partial(run_monitoring_evaluator_loop, monitoring_uc, shutdown_event=_shutdown_event))
            )

        if reader_repo is not None and file_storage is not None:
            logger.info("[Worker] Content extraction ENABLED — scheduling extraction loop.")
            loop_specs.append(
                (
                    "content-extraction",
                    partial(
                        run_content_extraction_loop,
                        book_repo,
                        reader_repo,
                        file_storage,
                        shutdown_event=_shutdown_event,
                    ),
                )
            )

        if _BACKUP_ENABLED:
            logger.info("[Worker] Automated backups ENABLED — scheduling backup loop.")
            loop_specs.append(("backup", _run_backup_loop))

        logger.info("[Worker] Running %d supervised background loop(s).", len(loop_specs))
        await asyncio.gather(*(_supervise(name, factory) for name, factory in loop_specs))
    except asyncio.CancelledError:
        logger.info("[Worker] Main task cancelled.")
    except Exception as exc:
        logger.critical("[Worker] Fatal unhandled exception in worker loop: %s", exc, exc_info=True)
        # Re-raise so the process exits non-zero. Swallowing it here made the
        # worker stop with code 0, indistinguishable from a clean shutdown.
        raise
    finally:
        logger.info("[Worker] Entering teardown …")
        await teardown_worker_dependencies(container)
        sentry_shutdown()
        shutdown_telemetry()
        logger.info("══ Worker shutdown complete. Bye! ══")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("[Worker] KeyboardInterrupt at top level — exiting cleanly.")
        sys.exit(0)
