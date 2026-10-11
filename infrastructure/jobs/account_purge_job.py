"""Background job: purge expired pending-deletion accounts.

BAYAN AUTH MIGRATION — Phase 10, Batch 10.A
────────────────────────────────────────────
Runs ``PurgeExpiredAccountsUseCase`` on a configurable interval.
Can be launched as an independent asyncio task.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal

from application.use_cases.auth.purge_expired_accounts_use_case import (
    PurgeExpiredAccountsInput,
    PurgeExpiredAccountsUseCase,
)
from shared.result import Err, Ok

logger = logging.getLogger(__name__)

# ── Tunable constants ───────────────────────────────────────────────────────────
_INTERVAL_HOURS: float = 24.0
_INITIAL_DELAY_SECONDS: float = 120.0

# ── Shutdown coordination ───────────────────────────────────────────────────────
_shutdown_event: asyncio.Event | None = None


# ── Public API ──────────────────────────────────────────────────────────────────
def install_signal_handlers(loop: asyncio.AbstractEventLoop) -> None:
    """Register SIGINT/SIGTERM so the job can be cancelled gracefully."""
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


async def run_account_purge_loop(
    use_case: PurgeExpiredAccountsUseCase,
    *,
    interval_hours: float = _INTERVAL_HOURS,
    initial_delay: float = _INITIAL_DELAY_SECONDS,
    older_than_days: int = 30,
    shutdown_event: asyncio.Event | None = None,
) -> None:
    """Run the account purge loop forever (until shutdown is requested).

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
        "[AccountPurge] Loop starting (interval=%.1fh, initial_delay=%.0fs).",
        interval_hours,
        initial_delay,
    )

    await _interruptible_sleep(initial_delay)

    while not shutdown_is_set():
        try:
            logger.info("[AccountPurge] ▶ starting purge cycle …")
            result = await use_case(
                PurgeExpiredAccountsInput(older_than_days=older_than_days),
            )
            match result:
                case Ok(report):
                    logger.info(
                        "[AccountPurge] ✓ purged %d accounts.",
                        report.purged_count,
                    )
                case Err(err):
                    logger.error("[AccountPurge] purge failed: %s", err)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("[AccountPurge] Unexpected error — continuing …")

        await _interruptible_sleep(interval_seconds)

    logger.info("[AccountPurge] Loop exited cleanly.")


async def _interruptible_sleep(seconds: float) -> None:
    """Sleep for *seconds* but wake immediately on shutdown."""
    if _shutdown_event is None:
        await asyncio.sleep(seconds)
        return
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(_shutdown_event.wait(), timeout=seconds)
