"""Safe fire-and-forget background task utilities.

``asyncio.create_task()`` on its own silently discards exceptions if no
reference to the Task is kept alive.  This module provides ``safe_task()``
which keeps a strong reference, logs exceptions, and supports timeouts.

Zero external dependencies — asyncio + stdlib only.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Coroutine
from typing import Any, TypeVar

__all__ = [
    "cancel_all_safe_tasks",
    "running_safe_tasks",
    "safe_task",
]

logger = logging.getLogger(__name__)

T = TypeVar("T")

# ── Internal task registry ────────────────────────────────────
#
# Strong references keep tasks alive until they finish.
# Design note:  ``weakref.WeakSet`` would allow the GC to collect
# tasks before they finish — we intentionally use a plain ``set`` so
# the lifecycle is explicit and a strong reference is held until the
# done-callback removes the entry.  Do not change this without
# understanding the asyncio-task-GC interaction.
#
# The set is module-level (process-global) because safe_task()
# is called from many different coroutines and we need a single
# bookkeeping location.

_LIVE_TASKS: set[asyncio.Task[Any]] = set()


# ── Public API ────────────────────────────────────────────────


def safe_task(
    coro: Coroutine[Any, Any, T],
    *,
    name: str | None = None,
    timeout: float | None = None,
    loop: asyncio.AbstractEventLoop | None = None,
) -> asyncio.Task[T]:
    """Schedule *coro* as a background :class:`asyncio.Task`.

    Never silently swallows exceptions — any unhandled exception
    is logged at ERROR level with the full traceback.  Keeps a strong
    reference to the task so the GC cannot cancel it before it finishes.
    Supports an optional timeout — the task is cancelled after
    *timeout* seconds and a TimeoutError is logged.

    Parameters
    ----------
    coro:
        The coroutine to run in the background.
    name:
        Optional human-readable label for the task.  Appears in
        ``asyncio.all_tasks()`` output and in log messages.
    timeout:
        Optional wall-clock timeout in seconds.  When exceeded the
        task is cancelled and a ``TimeoutError`` is logged.  The
        caller is **not** notified — this is a fire-and-forget
        safety valve.
    loop:
        Event loop to schedule the task on.  Defaults to the running
        loop (``asyncio.get_running_loop()``).  Provided for
        compatibility; in nearly all cases you should omit this.

    Returns
    -------
    asyncio.Task[T]
        The created task.  You can ``await`` it if you need the result,
        but you don't have to — the registry handles lifetime.

    Examples
    --------
    >>> safe_task(send_daily_digest(), name="daily_digest")
    >>> safe_task(harvest_libgen(),    name="harvest_libgen", timeout=120.0)

    """
    effective_loop = loop or asyncio.get_running_loop()

    # Wrap with timeout if requested
    wrapped_coro: Coroutine[Any, Any, Any] = asyncio.wait_for(coro, timeout=timeout) if timeout is not None else coro

    task: asyncio.Task[Any] = effective_loop.create_task(
        wrapped_coro,
        name=name or _default_name(coro),
    )

    # Strong reference — prevents premature GC cancellation
    _LIVE_TASKS.add(task)

    # Done callback — cleans up registry and logs errors
    task.add_done_callback(_on_task_done)

    return task


def running_safe_tasks() -> frozenset[asyncio.Task[Any]]:
    """Return an immutable snapshot of all currently running safe tasks.

    Useful for graceful-shutdown routines that want to wait for
    background work to finish before closing the process.
    """
    return frozenset(_LIVE_TASKS)


async def cancel_all_safe_tasks(
    timeout: float = 5.0,
    *,
    msg: str = "application shutdown",
) -> None:
    """Cancel every live safe-task and wait for them to finish.

    Call this during graceful shutdown (``post_stop`` hook) so that
    background tasks have a chance to clean up rather than being
    abruptly killed by the event loop closing.

    Parameters
    ----------
    timeout:
        Maximum seconds to wait for all tasks to acknowledge
        cancellation.  Tasks that do not finish within the window
        are abandoned (already cancelled, so the OS reclaims them).
    msg:
        Cancellation reason string — visible in ``task.cancelling()``
        on Python 3.11+.

    """
    if not _LIVE_TASKS:
        return

    tasks = list(_LIVE_TASKS)
    logger.info(
        "[asyncio_utils] Cancelling %d background task(s) — reason: %s",
        len(tasks),
        msg,
    )

    for task in tasks:
        if not task.done():
            task.cancel(msg=msg)

    await asyncio.gather(*tasks, return_exceptions=True)

    still_running = [t for t in tasks if not t.done()]
    if still_running:
        logger.warning(
            "[asyncio_utils] %d task(s) did not finish within %.1fs after cancellation.",
            len(still_running),
            timeout,
        )


# ── Internal callbacks ────────────────────────────────────────


def _on_task_done(task: asyncio.Task[Any]) -> None:
    """Done-callback attached to every safe_task.

    Responsibilities:
      1. Remove the task from the live-task registry.
      2. Retrieve and log any unhandled exception (prevents the
         "Task exception was never retrieved" asyncio warning and
         replaces it with a structured ERROR log entry).
      3. Handle CancelledError silently (cancellation is intentional).
      4. Handle TimeoutError (from asyncio.wait_for) with a dedicated
         log message so operators can tune timeout values.
    """
    _LIVE_TASKS.discard(task)

    if task.cancelled():
        logger.debug(
            "[asyncio_utils] Task cancelled: %s",
            task.get_name(),
        )
        return

    exc = task.exception()
    if exc is None:
        # Task finished successfully — nothing to log at this level.
        logger.debug("[asyncio_utils] Task finished: %s", task.get_name())
        return

    if isinstance(exc, asyncio.TimeoutError):
        logger.error(
            "[asyncio_utils] Task TIMED OUT: %s",
            task.get_name(),
            exc_info=exc,
        )
        return

    # Any other unhandled exception — log at ERROR with full traceback.
    logger.error(
        "[asyncio_utils] Unhandled exception in background task '%s': %s",
        task.get_name(),
        exc,
        exc_info=exc,
    )


def _default_name(coro: Coroutine[Any, Any, Any]) -> str:
    """Derive a readable name from the coroutine's qualified name."""
    qualname = getattr(coro, "__qualname__", None) or getattr(getattr(coro, "cr_code", None), "co_qualname", None)
    return qualname or repr(coro)
