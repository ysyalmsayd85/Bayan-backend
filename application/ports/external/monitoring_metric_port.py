"""Outbound Port — Monitoring Metric Reader.

application/ports/external/monitoring_metric_port.py
──────────────────────────────────────────────────────────────────────────────

B-7 (Phase 6): Supplies current numeric values for the named metrics the
monitoring rules evaluate.  Kept as a thin port so production can read real
values (Redis queue depths, system gauges) while tests inject canned values.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

__all__ = ["MonitoringMetricPort"]


@runtime_checkable
class MonitoringMetricPort(Protocol):
    """Read current values for the known monitoring metrics."""

    async def read_metric(self, metric: str) -> float | None:
        """Return the current value of *metric*, or ``None`` if unavailable."""
        ...
