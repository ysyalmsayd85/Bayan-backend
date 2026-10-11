"""Background job: refresh provider data for linked identities.

BAYAN AUTH MIGRATION — Phase 10, Batch 10.B
────────────────────────────────────────────
Runs ``RefreshProviderDataUseCase`` on a configurable interval.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal

from application.use_cases.auth.refresh_provider_data_use_case import (
    RefreshProviderDataInput,
    RefreshProviderDataUseCase,
)
from shared.result import Err, Ok

logger = logging.getLogger(__name__)

# ── Tunable constants ───────────────────────────────────────────────────────────
_INTERVAL_HOURS: float = 6.0
_INITIAL_DELAY_SECONDS: float = 60.0

# ── Shutdown coordination ───────────────────────────────────────────────────────
_shutdown_event: asyncio.Event | None = None


def install_signal_handlers(loop: asyncio.AbstractEventLoop) -> None:
    """Register SIGINT/SIGTERM for graceful shutdown."""
    global _shutdown_event
    if _shutdown_event is not None:
        return
    _shutdown_event = asyncio.Event()

    def _set(*_: object) -> None:
        if _shutdown_event is not None:
            _shutdown_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError, RuntimeError):
            loop.add_signal_handler(sig, _set)


def shutdown_is_set() -> bool:
    return _shutdown_event is not None and _shutdown_event.is_set()


async def run_provider_refresh_loop(
    use_case: RefreshProviderDataUseCase,
    *,
    interval_hours: float = _INTERVAL_HOURS,
    initial_delay: float = _INITIAL_DELAY_SECONDS,
    provider: str = "telegram",
    shutdown_event: asyncio.Event | None = None,
) -> None:
    """Run the provider data refresh loop forever (until shutdown).

    ``shutdown_event`` lets co-located jobs share a single event installed by
    the process entrypoint (so SIGTERM wakes them all instead of only the last
    registered handler).
    """
    global _shutdown_event
    if shutdown_event is not None:
        _shutdown_event = shutdown_event
    elif _shutdown_event is None:
        _shutdown_event = asyncio.Event()

    interval_seconds = max(60.0, interval_hours * 3600.0)

    logger.info(
        "[ProviderRefresh] Loop starting (interval=%.1fh, initial_delay=%.0fs).",
        interval_hours,
        initial_delay,
    )

    await _interruptible_sleep(initial_delay)

    while not shutdown_is_set():
        try:
            logger.info("[ProviderRefresh] ▶ starting refresh cycle …")
            result = await use_case(
                RefreshProviderDataInput(provider=provider),
            )
            match result:
                case Ok(report):
                    logger.info(
                        "[ProviderRefresh] ✓ checked=%d updated=%d.",
                        report.checked_count,
                        report.updated_count,
                    )
                case Err(err):
                    logger.error("[ProviderRefresh] refresh failed: %s", err)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception(
                "[ProviderRefresh] Unexpected error — continuing …",
            )

        await _interruptible_sleep(interval_seconds)

    logger.info("[ProviderRefresh] Loop exited cleanly.")


async def _interruptible_sleep(seconds: float) -> None:
    if _shutdown_event is None:
        await asyncio.sleep(seconds)
        return
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(_shutdown_event.wait(), timeout=seconds)
