"""entrypoints/_lifecycle.py — Shared graceful-shutdown utilities for all entrypoints.

Provides signal-handler installation and an interruptible sleep primitive used
by every Bayan runtime process.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal

logger = logging.getLogger("bayan.lifecycle")


def install_signal_handlers(shutdown_event: asyncio.Event) -> None:
    """Register SIGINT and SIGTERM to set *shutdown_event*.

    Safe to call multiple times on different events; each call replaces the
    previous handlers.
    """
    loop = asyncio.get_running_loop()

    def _signal_handler(sig: signal.Signals) -> None:
        logger.info("[Lifecycle] Received %s — initiating graceful shutdown.", sig.name)
        shutdown_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError, RuntimeError):
            loop.add_signal_handler(sig, _signal_handler, sig)


async def interruptible_sleep(
    seconds: float,
    shutdown_event: asyncio.Event | None,
) -> None:
    """Sleep for *seconds* but wake instantly when *shutdown_event* is set."""
    if shutdown_event is None:
        await asyncio.sleep(seconds)
        return
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(shutdown_event.wait(), timeout=seconds)


def setup_basic_logging(level_override: str | None = None) -> None:
    """Configure process-wide logging consistent across every entrypoint.

    Delegates to the single canonical ``shared.logging_config.configure_logging``
    so that all services honour the same ``LOG_LEVEL`` / ``LOG_FORMAT`` env-vars
    and the same rotating-file + structured-JSON behaviour.  A bare
    ``logging.basicConfig`` here used to silently ignore ``LOG_FORMAT=json``.
    """
    from shared.logging_config import configure_logging

    level = logging.INFO if level_override is None else level_override
    configure_logging(level=level)
    logging.getLogger("aiogram").setLevel(logging.WARNING)
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
