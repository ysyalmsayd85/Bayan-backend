"""Redis-backed MonitoringMetricPort implementation.

infrastructure/adapters/redis_monitoring_metric_reader.py
──────────────────────────────────────────────────────────────────────────────

B-7 (Phase 6): Supplies real metric values from Redis:

* ``queue_depth``  — XLEN of the harvest queue stream.
* ``failed_jobs``  — LLEN of the failed-jobs list (present, best-effort).
* ``error_rate`` / ``response_time`` / ``disk_usage`` / ``memory_usage`` —
  read from publisher-written keys under ``bayan:monitoring:metrics:{name}``.
  When a key is absent the reader returns ``None`` and the evaluator simply
  skips that rule (no alert is emitted for an unknown metric value).
"""

from __future__ import annotations

import logging
from typing import Any

from redis.exceptions import RedisError

logger = logging.getLogger("bayan.adapters.monitoring_metrics")

_HARVEST_QUEUE_STREAM = "harvest:queue"
_FAILED_JOBS_KEY = "bayan:monitoring:failed_jobs"
_METRICS_PREFIX = "bayan:monitoring:metrics:"


class RedisMonitoringMetricReader:
    """Implements :class:`MonitoringMetricPort` on top of Redis."""

    def __init__(self, redis: Any) -> None:
        """Inject the Redis async client."""
        self._redis = redis

    async def read_metric(self, metric: str) -> float | None:
        """Return the current numeric value of *metric*, or ``None``."""
        try:
            if metric == "queue_depth":
                depth = await self._redis.xlen(_HARVEST_QUEUE_STREAM)
                return float(depth) if depth is not None else None
            if metric == "failed_jobs":
                count = await self._redis.llen(_FAILED_JOBS_KEY)
                return float(count) if count is not None else None

            raw = await self._redis.get(f"{_METRICS_PREFIX}{metric}")
            if raw is None:
                return None
            decoded = raw.decode() if isinstance(raw, bytes) else raw
            return float(decoded)
        except (RedisError, ConnectionError, TypeError, ValueError) as exc:
            logger.warning("[monitoring-metrics] read_metric(%s) failed: %s", metric, exc)
            return None
