"""Background job: evaluate monitoring rules and emit alerts.

infrastructure/jobs/monitoring_evaluator_job.py
──────────────────────────────────────────────────────────────────────────────

B-7 (Phase 6): Runs ``EvaluateMonitoringRulesUseCase`` on a configurable
interval, emitting alerts to the Redis alerts list whenever a rule's
threshold is breached.  Launched as an independent asyncio task (mirrors
``account_purge_job``).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal

from application.use_cases.monitoring.evaluate_monitoring_rules_use_case import (
    EvaluateMonitoringRulesUseCase,
)
from shared.result import Err, Ok

logger = logging.getLogger(__name__)

_INTERVAL_SECONDS: float = 60.0
_INITIAL_DELAY_SECONDS: float = 5.0

_shutdown_event: asyncio.Event | None = None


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


async def run_monitoring_evaluator_loop(
    use_case: EvaluateMonitoringRulesUseCase,
    *,
    interval_seconds: float = _INTERVAL_SECONDS,
    initial_delay: float = _INITIAL_DELAY_SECONDS,
    shutdown_event: asyncio.Event | None = None,
) -> None:
    """Run the monitoring-rule evaluator loop forever (until shutdown).

    ``shutdown_event`` lets co-located jobs share a single event installed by
    the process entrypoint (so SIGTERM wakes them all instead of only the last
    registered handler).
    """
    global _shutdown_event
    if shutdown_event is not None:
        _shutdown_event = shutdown_event
    elif _shutdown_event is None:
        _shutdown_event = asyncio.Event()

    interval = max(15.0, interval_seconds)

    await _interruptible_sleep(initial_delay)

    while not shutdown_is_set():
        try:
            result = await use_case()
            match result:
                case Ok(report):
                    logger.info(
                        "[Monitoring] cycle complete — evaluated=%d alerts=%d.",
                        report.rules_evaluated,
                        report.alerts_emitted,
                    )
                case Err(err):
                    logger.warning("[Monitoring] evaluation failed: %s", err)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("[Monitoring] Unexpected error — continuing …")

        await _interruptible_sleep(interval)

    logger.info("[Monitoring] Loop exited cleanly.")


async def _interruptible_sleep(seconds: float) -> None:
    """Sleep for *seconds* but wake immediately on shutdown."""
    if _shutdown_event is None:
        await asyncio.sleep(seconds)
        return
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(_shutdown_event.wait(), timeout=seconds)
