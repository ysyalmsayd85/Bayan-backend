"""Background job: clean up expired sessions.

BAYAN AUTH MIGRATION — Phase 10, Batch 10.B
────────────────────────────────────────────
Periodically removes stale session records (past ``expires_at``)
from the session store via ``SessionRepo.delete_expired_sessions``.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal

from application.ports.repositories.session_repo import SessionRepo
from shared.result import Err, Ok

logger = logging.getLogger(__name__)

# ── Tunable constants ───────────────────────────────────────────────────────────
_INTERVAL_HOURS: float = 1.0
_INITIAL_DELAY_SECONDS: float = 30.0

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


async def run_session_cleanup_loop(
    session_repo: SessionRepo,
    *,
    interval_hours: float = _INTERVAL_HOURS,
    initial_delay: float = _INITIAL_DELAY_SECONDS,
    shutdown_event: asyncio.Event | None = None,
) -> None:
    """Run the session cleanup loop forever (until shutdown).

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
        "[SessionCleanup] Loop starting (interval=%.1fh, initial_delay=%.0fs).",
        interval_hours,
        initial_delay,
    )

    await _interruptible_sleep(initial_delay)

    while not shutdown_is_set():
        try:
            logger.info("[SessionCleanup] ▶ starting cleanup cycle …")
            result = await session_repo.delete_expired_sessions()
            match result:
                case Ok(deleted):
                    if deleted:
                        logger.info(
                            "[SessionCleanup] ✓ removed %d expired sessions.",
                            deleted,
                        )
                case Err(err):
                    logger.error("[SessionCleanup] cleanup failed: %s", err)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception(
                "[SessionCleanup] Unexpected error — continuing …",
            )

        await _interruptible_sleep(interval_seconds)

    logger.info("[SessionCleanup] Loop exited cleanly.")


async def _interruptible_sleep(seconds: float) -> None:
    if _shutdown_event is None:
        await asyncio.sleep(seconds)
        return
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(_shutdown_event.wait(), timeout=seconds)
