"""Application entry-point for the Telegram bot.

entrypoints/bot_main.py
──────────────────────────────────────────────────────────────────────────────
Canonical Bayan Telegram Bot entrypoint — runs aiogram polling, a health
server, and the outbox delivery consumer.

Usage
    python -m entrypoints.bot_main

PHASE 1 AUDIT FIX (Critical)
────────────────────────────
* C-6: the /health handler now wraps each DB/Redis check in
  ``asyncio.wait_for(..., timeout=3)`` and reports a per-dependency status,
  so a hung backend can no longer make the probe hang (which previously let
  the orchestrator kill the container). Returns 503 when any check fails.

PHASE 2 AUDIT FIX (High)
────────────────────────
* H-7: ``_run_polling`` cleanup now awaits the polling task after cancelling
  it and guards ``exception()`` against CancelledError / InvalidStateError, so
  shutdown can no longer crash while reading the task's final state.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from redis.asyncio import Redis

import aiohttp.web
from aiogram import Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.base import BaseStorage
from aiogram.fsm.storage.redis import RedisStorage
from prometheus_client import generate_latest
from sqlalchemy import text

from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.book_request_repo import BookRequestRepo
from application.ports.repositories.category_repo import CategoryRepo
from config.branding import APP_NAME, VERSION
from entrypoints._lifecycle import install_signal_handlers, setup_basic_logging
from infrastructure.bootstrap import DepsBot, setup_dependencies, teardown_dependencies
from infrastructure.consumers.outbox_delivery_consumer import OutboxDeliveryConsumer
from infrastructure.consumers.redis_stream_consumer import RedisStreamDeliveryConsumer
from infrastructure.database.engine import get_async_session_factory
from presentation.telegram.router import main_router
from shared.sentry import init_sentry as bot_sentry_init

logger = logging.getLogger("bayan.bot")

_HEALTH_PORT = int(os.environ.get("HEALTH_PORT", "8080"))
_HEALTH_HOST = os.environ.get("HEALTH_HOST", "0.0.0.0")


# ── Enhanced health handler (Phase 18 + C-6 fix) ──────────────────────────────
async def _metrics_handler(request: aiohttp.web.Request) -> aiohttp.web.Response:
    """Prometheus metrics endpoint for the bot health server."""
    return aiohttp.web.Response(
        body=generate_latest(),
        content_type="text/plain; version=0.0.4",
    )


async def _health_handler(request: aiohttp.web.Request) -> aiohttp.web.Response:
    """Liveness + readiness probe with per-dependency timeout.

    FIX C-6: each check is wrapped in ``asyncio.wait_for(..., timeout=3.0)``
    so a hung backend cannot hang the probe indefinitely.
    """
    bot: DepsBot | None = request.app.get("bot")
    if bot is None:
        return aiohttp.web.json_response(
            {"status": "unhealthy", "error": "bot not in app context"},
            status=503,
        )

    checks: dict[str, str] = {}
    healthy = True

    try:
        factory = get_async_session_factory()
        async with factory() as session:
            await asyncio.wait_for(session.execute(text("SELECT 1")), timeout=3.0)
        checks["database"] = "ok"
    except TimeoutError:
        checks["database"] = "timeout"
        healthy = False
    except Exception as e:
        checks["database"] = f"error: {type(e).__name__}: {e}"
        healthy = False

    try:
        from redis.asyncio import Redis as _RedisType

        redis_client = bot.resolve(_RedisType)
        await asyncio.wait_for(redis_client.ping(), timeout=3.0)
        checks["redis"] = "ok"
    except TimeoutError:
        checks["redis"] = "timeout"
        healthy = False
    except Exception as e:
        checks["redis"] = f"error: {type(e).__name__}: {e}"
        healthy = False

    if not healthy:
        logger.warning("Health check failed: %s", checks)

    return aiohttp.web.json_response(
        {
            "status": "ok" if healthy else "unhealthy",
            "service": "bayan-bot",
            "checks": checks,
        },
        status=200 if healthy else 503,
    )


async def _run_health_server(shutdown_event: asyncio.Event, bot: DepsBot) -> None:
    """Run health server with bot injected into app."""
    app = aiohttp.web.Application()
    app["bot"] = bot
    app.router.add_get("/health", _health_handler)
    app.router.add_get("/", _health_handler)
    app.router.add_get("/metrics", _metrics_handler)
    runner = aiohttp.web.AppRunner(app, access_log=None, handle_signals=False)
    await runner.setup()
    site = aiohttp.web.TCPSite(
        runner,
        host=_HEALTH_HOST,
        port=_HEALTH_PORT,
        shutdown_timeout=5.0,
    )
    await site.start()
    logger.info("[Health] Listening on http://%s:%d/health", _HEALTH_HOST, _HEALTH_PORT)
    await shutdown_event.wait()
    await runner.cleanup()
    logger.info("[Health] Stopped.")


# ── Bot / Dispatcher factory ───────────────────────────────────────────────────
def _create_bot() -> DepsBot:
    token = os.environ.get("BOT_TOKEN")
    if not token:
        raise RuntimeError("BOT_TOKEN environment variable is not set.")
    return DepsBot(
        token=token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )


def _create_dispatcher() -> tuple[Dispatcher, Redis | None]:
    redis_url = os.environ.get("REDIS_URL")
    storage: BaseStorage
    redis_client: Redis | None = None
    if redis_url:
        from redis.asyncio import Redis as AsyncRedis

        redis_client = AsyncRedis.from_url(redis_url, decode_responses=False)
        storage = RedisStorage(redis=redis_client)
        logger.info("[Dispatcher] Using RedisStorage for FSM.")
    else:
        from aiogram.fsm.storage.memory import MemoryStorage

        storage = MemoryStorage()
        logger.warning("[Dispatcher] REDIS_URL not set — using MemoryStorage")
    return Dispatcher(storage=storage), redis_client


async def _run_polling(
    dp: Dispatcher,
    bot: DepsBot,
    shutdown_event: asyncio.Event,
) -> None:
    await bot.delete_webhook(drop_pending_updates=True)
    polling_task = asyncio.create_task(
        dp.start_polling(bot, drop_pending_updates=True, handle_signals=False),
        name="aiogram_polling",
    )
    await asyncio.wait(
        [polling_task, asyncio.create_task(shutdown_event.wait())],
        return_when=asyncio.FIRST_COMPLETED,
    )
    if not polling_task.done():
        logger.info("[Polling] Stopping aiogram dispatcher …")
        await dp.stop_polling()
        try:
            await asyncio.wait_for(polling_task, timeout=10.0)
        except TimeoutError:
            logger.warning("[Polling] Polling task did not stop in time; cancelling.")
            polling_task.cancel()
            try:
                await polling_task
            except asyncio.CancelledError:
                logger.info("[Polling] Polling task cancelled cleanly.")

    if not polling_task.cancelled():
        try:
            exc = polling_task.exception()
        except asyncio.CancelledError:
            logger.info("[Polling] Task was cancelled before its exception could be read.")
            exc = None
        except asyncio.InvalidStateError:
            logger.warning("[Polling] Task not finished while reading exception — skipping re-raise.")
            exc = None
        if isinstance(exc, BaseException):
            logger.error("[Polling] Polling task exited with an exception — re-raising.")
            raise exc

    shutdown_event.set()


# ── Main ──────────────────────────────────────────────────────────────────────
async def main() -> None:
    """Start the bot, register handlers, and run polling with health server."""
    setup_basic_logging()
    logger.info("═══════════════════════════════════════════")
    logger.info("  %s v%s — Bot starting up", APP_NAME, VERSION)
    logger.info("═══════════════════════════════════════════")

    bot_sentry_init(service_name="bayan-bot")
    bot = _create_bot()
    dp, fsm_redis_client = _create_dispatcher()

    try:
        await setup_dependencies(bot)
    except Exception:
        logger.critical("[Startup] Dependency wiring failed.", exc_info=True)
        await bot.session.close()
        sys.exit(1)

    dp.include_router(main_router)
    shutdown_event: asyncio.Event = asyncio.Event()
    install_signal_handlers(shutdown_event)

    outbox_consumer = OutboxDeliveryConsumer(
        bot=bot,
        request_repo=bot.resolve(BookRequestRepo),  # type: ignore[type-abstract]
        book_repo=bot.resolve(BookRepo),  # type: ignore[type-abstract]
        category_repo=bot.resolve(CategoryRepo),  # type: ignore[type-abstract]
    )

    redis_client: Redis | None = None
    with contextlib.suppress(Exception):
        redis_client = bot.resolve(Redis)
    stream_consumer: RedisStreamDeliveryConsumer | None = None
    if redis_client is not None:
        stream_consumer = RedisStreamDeliveryConsumer(
            bot=bot,
            redis=redis_client,
            request_repo=bot.resolve(BookRequestRepo),  # type: ignore[type-abstract]
            book_repo=bot.resolve(BookRepo),  # type: ignore[type-abstract]
            category_repo=bot.resolve(CategoryRepo),  # type: ignore[type-abstract]
        )
        logger.info("[Main] Redis Stream consumer enabled.")
    else:
        logger.warning("[Main] Redis client not available — stream consumer disabled.")

    # P3-10: single-writer discipline — only start the consumer(s) matching
    # the configured DELIVERY_MODE.  "dual" starts both (legacy compat).
    from config.settings import get_settings

    delivery_mode = get_settings().DELIVERY_MODE
    logger.info("[Main] Delivery mode: %s", delivery_mode)

    logger.info("[Main] Starting polling, health server, and consumers …")
    tasks = [
        _run_polling(dp, bot, shutdown_event),
        _run_health_server(shutdown_event, bot),
    ]

    if delivery_mode in ("outbox", "dual"):
        tasks.append(outbox_consumer.run(shutdown_event))
        logger.info("[Main] Outbox consumer enabled (mode=%s).", delivery_mode)
    else:
        logger.info("[Main] Outbox consumer disabled (mode=%s — stream-only).", delivery_mode)

    if stream_consumer is not None and delivery_mode in ("stream", "dual"):
        tasks.append(stream_consumer.run(shutdown_event))
        logger.info("[Main] Stream consumer enabled (mode=%s).", delivery_mode)
    elif stream_consumer is not None:
        logger.info("[Main] Stream consumer disabled (mode=%s — outbox-only).", delivery_mode)

    try:
        await asyncio.gather(*tasks)
    except asyncio.CancelledError:
        logger.info("[Main] Tasks cancelled.")
    except Exception:
        logger.critical("[Main] Unhandled exception.", exc_info=True)
    finally:
        logger.info("[Main] Entering teardown …")
        if fsm_redis_client is not None:
            with contextlib.suppress(Exception):
                await fsm_redis_client.aclose()
                logger.info("[Main] FSM Redis client closed.")
        await teardown_dependencies(bot)
        await bot.session.close()
        logger.info("[Main] Bot session closed.")
        logger.info("══ Shutdown complete. Bye! ══")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("[Main] KeyboardInterrupt at top level — exiting.")
        sys.exit(0)
