"""Independent Book Import / Harvest worker.

Runs ONLY the book-import subsystem (harvest queue + daily discovery).
It is intentionally isolated from the core worker so import failures/crashes
do not affect API, bot, or core background jobs.

Usage:
    python -m entrypoints.book_import_worker_main
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import sys
from collections.abc import Awaitable, Callable
from functools import partial
from typing import Any

import aiohttp.web
from sqlalchemy import text

from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.daily_queue_repo import DailyQueueRepo
from config.settings import get_settings
from domain.entities.book_request import RequestStatus
from domain.entities.daily_queue_item import DailyQueueItem
from entrypoints._lifecycle import install_signal_handlers, setup_basic_logging
from infrastructure.bootstrap import FakeBot, setup_dependencies, teardown_worker_dependencies
from infrastructure.database.engine import get_async_engine
from shared.result import Err, Ok
from shared.sentry import init_sentry as sentry_init
from shared.sentry import sentry_shutdown
from shared.telemetry import init_telemetry, shutdown_telemetry
from shared.tracing import get_tracer, span

logger = logging.getLogger("bayan.book_import_worker")
_TRACER = get_tracer("bayan.book_import_worker")

WORKER_ID: str = os.environ.get("BOOK_IMPORT_WORKER_ID", os.environ.get("WORKER_ID", ""))[:8] or "import"

_IDLE_SLEEP: float = float(os.environ.get("BOOK_IMPORT_IDLE_SLEEP_SECONDS", os.environ.get("IDLE_SLEEP_SECONDS", "10")))
_ERROR_SLEEP: float = float(
    os.environ.get("BOOK_IMPORT_ERROR_SLEEP_SECONDS", os.environ.get("ERROR_SLEEP_SECONDS", "30"))
)
_BATCH_SIZE: int = int(os.environ.get("BOOK_IMPORT_BATCH_SIZE", os.environ.get("WORKER_BATCH_SIZE", "10")))
_DISCOVERY_ENABLED: bool = os.environ.get(
    "BOOK_IMPORT_DISCOVERY_ENABLED", os.environ.get("DISCOVERY_ENABLED", "true")
).strip().lower() in ("1", "true", "yes", "on")
_DISCOVERY_INTERVAL_HOURS: float = float(os.environ.get("DISCOVERY_INTERVAL_HOURS", "24"))
_DISCOVERY_INITIAL_DELAY_SECONDS: float = float(os.environ.get("DISCOVERY_INITIAL_DELAY_SECONDS", "60"))
_NOTIFY_CHANNEL: str = "new_queue_item"

_shutdown_event: asyncio.Event | None = None
_queue_notify_event: asyncio.Event | None = None
_inflight: set[asyncio.Task[None]] = set()


def _shutdown_is_set() -> bool:
    return _shutdown_event is not None and _shutdown_event.is_set()


async def _interruptible_sleep(seconds: float) -> None:
    if _shutdown_event is None:
        await asyncio.sleep(seconds)
        return
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(_shutdown_event.wait(), timeout=seconds)


async def _interruptible_idle_sleep(seconds: float) -> None:
    if _queue_notify_event is None or _shutdown_event is None:
        await _interruptible_sleep(seconds)
        return
    shutdown_task = asyncio.create_task(_shutdown_event.wait())
    notify_task = asyncio.create_task(_queue_notify_event.wait())
    try:
        await asyncio.wait({shutdown_task, notify_task}, timeout=seconds, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in (shutdown_task, notify_task):
            if not task.done():
                task.cancel()
        await asyncio.gather(shutdown_task, notify_task, return_exceptions=True)
    _queue_notify_event.clear()


def _on_queue_notification(connection: object, pid: int, channel: str, payload: str) -> None:
    if _queue_notify_event is not None and not _shutdown_is_set():
        _queue_notify_event.set()


async def _listen_for_queue_notifications(dsn: str) -> None:
    global _queue_notify_event
    _queue_notify_event = asyncio.Event()
    if not dsn:
        return
    engine = get_async_engine()  # type: ignore[no-untyped-call]
    try:
        async with engine.connect() as conn:
            raw = await conn.get_raw_connection()
            dbapi_connection = raw.dbapi_connection
            pg_conn = getattr(dbapi_connection, "driver_connection", dbapi_connection)
            await pg_conn.add_listener(_NOTIFY_CHANNEL, _on_queue_notification)
            logger.info("[BookImport] Listening for queue notifications on '%s'.", _NOTIFY_CHANNEL)
            while not _shutdown_is_set():
                await asyncio.sleep(1)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.warning("[BookImport] LISTEN/%s unavailable; polling only: %s", _NOTIFY_CHANNEL, exc)


async def _process_one_item(
    item: DailyQueueItem, harvest_uc: Callable[..., Awaitable[Any]], queue_repo: DailyQueueRepo, book_repo: BookRepo
) -> None:
    # Lazy import keeps module import safe when harvest deps missing.
    from application.use_cases.harvest_book_use_case import HarvestBookInput

    queue_id = item.id
    book_id = item.book_id
    source = item.source
    with span(
        _TRACER,
        f"book_import.harvest.{source or 'unknown'}",
        {"queue_id": str(queue_id), "book_id": str(book_id) if book_id else ""},
    ) as s:
        title = getattr(item, "title", "")
        author = getattr(item, "author", "غير معروف")
        if not title:
            if book_id is None:
                logger.error("[BookImport] Missing title/book_id for queue_id=%s; marking FAILED.", queue_id)
                with contextlib.suppress(Exception):
                    await queue_repo.mark_status(queue_id, RequestStatus.FAILED)
                s.set_attribute("harvest.status", "failed_no_title")
                return
            book_result = await book_repo.get_by_id(book_id)
            if isinstance(book_result, Ok):
                book = book_result.unwrap()
                title = book.title
                author = book.author or "غير معروف"
            else:
                with contextlib.suppress(Exception):
                    await queue_repo.mark_status(queue_id, RequestStatus.FAILED)
                s.set_attribute("harvest.status", "failed_no_book")
                return

        try:
            result = await harvest_uc(HarvestBookInput(queue_item=item, book_title=title, book_author=author))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("[BookImport] Harvest exception queue_id=%s book_id=%s: %s", queue_id, book_id, exc)
            s.record_exception(exc)
            with contextlib.suppress(Exception):
                await queue_repo.increment_retries(queue_id)
            return

        if isinstance(result, Err):
            logger.warning("[BookImport] Harvest failed queue_id=%s: %s", queue_id, result.unwrap_err())
            s.set_attribute("harvest.status", "failed")
            return
        s.set_attribute("harvest.status", "success")


async def _run_harvest_loop(
    harvest_uc: Callable[..., Awaitable[Any]], queue_repo: DailyQueueRepo, book_repo: BookRepo
) -> None:
    logger.info(
        "[BookImport] Harvest loop started (idle=%.0fs error=%.0fs batch=%d).", _IDLE_SLEEP, _ERROR_SLEEP, _BATCH_SIZE
    )
    consecutive_errors = 0
    while not _shutdown_is_set():
        try:
            batch_result = await queue_repo.get_next_batch(limit=_BATCH_SIZE)
            if not isinstance(batch_result, Ok):
                await _interruptible_sleep(_IDLE_SLEEP)
                continue
            batch = batch_result.unwrap()
            if not batch:
                await _interruptible_idle_sleep(_IDLE_SLEEP)
                continue

            async def _safe(item: DailyQueueItem) -> None:
                if _shutdown_is_set():
                    return
                try:
                    await _process_one_item(item, harvest_uc, queue_repo, book_repo)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("[BookImport] Item crashed queue_id=%s", getattr(item, "id", "?"))
                    with contextlib.suppress(Exception):
                        await queue_repo.increment_retries(item.id)

            tasks = [asyncio.create_task(_safe(item), name=f"book-import-{item.id}") for item in batch]
            for t in tasks:
                _inflight.add(t)
                t.add_done_callback(_inflight.discard)
            await asyncio.gather(*tasks, return_exceptions=False)
            consecutive_errors = 0
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            consecutive_errors += 1
            backoff = min(_ERROR_SLEEP * (2 ** min(consecutive_errors - 1, 5)), 300.0)
            logger.error(
                "[BookImport] Loop error #%d, backoff %.0fs: %s", consecutive_errors, backoff, exc, exc_info=True
            )
            await _interruptible_sleep(backoff)
    logger.info("[BookImport] Harvest loop exited.")


async def _run_discovery_loop(discovery_uc: Callable[..., Awaitable[Any]]) -> None:
    interval_seconds = max(60.0, _DISCOVERY_INTERVAL_HOURS * 3600.0)
    await _interruptible_sleep(_DISCOVERY_INITIAL_DELAY_SECONDS)
    while not _shutdown_is_set():
        try:
            result = await discovery_uc()
            if isinstance(result, Ok):
                report = result.unwrap()
                logger.info(
                    "[BookImport] Discovery cycle: discovered=%d inserted=%d enqueued=%d failed_subjects=%d",
                    report.books_discovered,
                    report.books_inserted,
                    report.queue_items_enqueued,
                    report.subjects_failed,
                )
            else:
                logger.error("[BookImport] Discovery returned error: %s", result.unwrap_err())
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.error("[BookImport] Discovery cycle failed: %s", exc, exc_info=True)
        await _interruptible_sleep(interval_seconds)


async def _supervise(name: str, factory: Callable[[], Awaitable[None]]) -> None:
    while not _shutdown_is_set():
        try:
            await factory()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.critical("[BookImport] Loop '%s' crashed: %s", name, exc, exc_info=True)
        if _shutdown_is_set():
            return
        logger.error("[BookImport] Loop '%s' exited unexpectedly; restarting in %.0fs.", name, _ERROR_SLEEP)
        await _interruptible_sleep(_ERROR_SLEEP)


async def _health_handler(request: aiohttp.web.Request) -> aiohttp.web.Response:
    container: FakeBot | None = request.app.get("container")
    if container is None:
        return aiohttp.web.json_response({"status": "unhealthy", "service": "bayan-book-import"}, status=503)
    checks: dict[str, object] = {}
    healthy = True
    try:
        from infrastructure.database.engine import get_async_session_factory

        factory = get_async_session_factory()
        async with factory() as session:
            await asyncio.wait_for(session.execute(text("SELECT 1")), timeout=5.0)
        checks["database"] = "ok"
    except Exception as e:
        checks["database"] = f"error:{type(e).__name__}"
        healthy = False
    try:
        from redis.asyncio import Redis as _RedisType

        redis_client = container.resolve(_RedisType)
        await asyncio.wait_for(redis_client.ping(), timeout=5.0)
        checks["redis"] = "ok"
    except Exception as e:
        checks["redis"] = f"error:{type(e).__name__}"
        healthy = False
    checks["book_import_enabled"] = get_settings().BOOK_IMPORT_ENABLED
    checks["inflight_tasks"] = len(_inflight)
    return aiohttp.web.json_response(
        {
            "status": "ok" if healthy else "unhealthy",
            "service": "bayan-book-import",
            "worker_id": WORKER_ID,
            "checks": checks,
        },
        status=200 if healthy else 503,
    )


async def _run_health_server(container: FakeBot) -> None:
    settings = get_settings()
    app = aiohttp.web.Application()
    app["container"] = container
    app.router.add_get("/health", _health_handler)
    app.router.add_get("/", _health_handler)
    runner = aiohttp.web.AppRunner(app, access_log=None, handle_signals=False)
    await runner.setup()
    site = aiohttp.web.TCPSite(
        runner,
        host=settings.BOOK_IMPORT_WORKER_HEALTH_HOST,
        port=settings.BOOK_IMPORT_WORKER_HEALTH_PORT,
        shutdown_timeout=5.0,
    )
    await site.start()
    logger.info(
        "[BookImport] Health on http://%s:%d/health",
        settings.BOOK_IMPORT_WORKER_HEALTH_HOST,
        settings.BOOK_IMPORT_WORKER_HEALTH_PORT,
    )
    while not _shutdown_is_set():
        await _interruptible_sleep(1.0)
    await runner.cleanup()


async def main() -> None:
    setup_basic_logging()
    settings = get_settings()
    logger.info("═══════════════════════════════════════════")
    logger.info("  Book Import Worker — starting  id=%s", WORKER_ID)
    logger.info("═══════════════════════════════════════════")

    if not settings.BOOK_IMPORT_ENABLED:
        logger.warning("[BookImport] BOOK_IMPORT_ENABLED=false — exiting without starting import loops.")
        return

    init_telemetry(service_name="bayan-book-import-worker")
    sentry_init(service_name="bayan-book-import-worker")

    global _shutdown_event
    _shutdown_event = asyncio.Event()
    install_signal_handlers(_shutdown_event)

    container = FakeBot()
    try:
        await setup_dependencies(container)
    except Exception as exc:
        logger.critical("[BookImport] Dependency wiring failed: %s", exc, exc_info=True)
        sys.exit(1)

    # Resolve import-only use cases lazily (must exist when enabled).
    try:
        from application.use_cases.harvest_book_use_case import HarvestBookUseCase
    except Exception as exc:
        logger.critical("[BookImport] Cannot import HarvestBookUseCase: %s", exc, exc_info=True)
        await teardown_worker_dependencies(container)
        sys.exit(1)

    try:
        harvest_uc = container.resolve(HarvestBookUseCase)
    except Exception as exc:
        logger.critical(
            "[BookImport] HarvestBookUseCase not wired (BOOK_IMPORT_ENABLED=%s): %s",
            settings.BOOK_IMPORT_ENABLED,
            exc,
            exc_info=True,
        )
        await teardown_worker_dependencies(container)
        sys.exit(1)

    queue_repo: DailyQueueRepo = container.resolve(DailyQueueRepo)  # type: ignore[type-abstract]
    book_repo: BookRepo = container.resolve(BookRepo)  # type: ignore[type-abstract]

    discovery_uc = None
    if _DISCOVERY_ENABLED:
        try:
            from application.use_cases.run_daily_discovery_use_case import RunDailyDiscoveryUseCase

            discovery_uc = container.resolve(RunDailyDiscoveryUseCase)
        except Exception as exc:
            logger.warning("[BookImport] Discovery unavailable; continuing harvest-only: %s", exc)

    specs: list[tuple[str, Callable[[], Awaitable[None]]]] = [
        ("harvest", partial(_run_harvest_loop, harvest_uc, queue_repo, book_repo)),
        ("queue-notify", partial(_listen_for_queue_notifications, os.environ.get("DATABASE_URL", ""))),
        ("health", partial(_run_health_server, container)),
    ]
    if discovery_uc is not None:
        specs.append(("discovery", partial(_run_discovery_loop, discovery_uc)))

    try:
        logger.info("[BookImport] Running %d supervised loops.", len(specs))
        await asyncio.gather(*(_supervise(name, factory) for name, factory in specs))
    except asyncio.CancelledError:
        logger.info("[BookImport] Cancelled.")
    finally:
        logger.info(
            "[BookImport] Shutting down (timeout=%ss, inflight=%d)...",
            settings.BOOK_IMPORT_SHUTDOWN_TIMEOUT_SECONDS,
            len(_inflight),
        )
        _shutdown_event.set()
        if _inflight:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(
                    asyncio.gather(*list(_inflight), return_exceptions=True),
                    timeout=settings.BOOK_IMPORT_SHUTDOWN_TIMEOUT_SECONDS,
                )
        await teardown_worker_dependencies(container)
        sentry_shutdown()
        shutdown_telemetry()
        logger.info("[BookImport] Shutdown complete.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("[BookImport] KeyboardInterrupt — exiting.")
        sys.exit(0)
