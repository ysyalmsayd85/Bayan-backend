"""Redis-backed MonitoringRuleRepo adapter.

infrastructure/adapters/redis_monitoring_rule_repo.py
──────────────────────────────────────────────────────────────────────────────

B-7 (Phase 6): Persists monitoring rules as JSON documents under
``bayan:monitoring:rules:*`` and triggered alerts in the
``bayan:monitoring:alerts`` Redis list — the same layout the admin surface
(``admin_monitoring_reports.py``) reads, so the evaluator and dashboard share
one source of truth.

All failure modes degrade to ``Result`` values (never raise) so the
background evaluator can tolerate a transient Redis outage.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from redis.exceptions import RedisError

from domain.entities.monitoring_rule import MonitoringAlert, MonitoringRule
from shared.errors import AppError
from shared.result import Err, Ok, Result

logger = logging.getLogger("bayan.adapters.monitoring_rules")

_RULES_PREFIX = "bayan:monitoring:rules:"
_ALERTS_KEY = "bayan:monitoring:alerts"
_ALERTS_MAX = 50


class RedisMonitoringRuleRepo:
    """Implements :class:`MonitoringRuleRepo` on top of Redis."""

    def __init__(self, redis: Any) -> None:
        """Inject the Redis async client."""
        self._redis = redis

    async def list_rules(self) -> Result[list[MonitoringRule], AppError]:
        try:
            rules: list[MonitoringRule] = []
            cursor: int | str = 0
            while True:
                cursor, keys = await self._redis.scan(
                    cursor=cursor,
                    match=f"{_RULES_PREFIX}*",
                    count=100,
                )
                for key in keys:
                    key_str = key.decode() if isinstance(key, bytes) else str(key)
                    raw = await self._redis.get(key_str)
                    if not raw:
                        continue
                    decoded = raw.decode() if isinstance(raw, bytes) else raw
                    data = json.loads(decoded)
                    rules.append(MonitoringRule.from_dict(data))
                if not cursor:
                    break
            return Ok(rules)
        except (RedisError, ConnectionError, json.JSONDecodeError) as exc:
            logger.warning("[monitoring-rules] list_rules failed: %s", exc)
            return Err(AppError.UNAVAILABLE)

    async def get_rule(self, rule_id: str) -> Result[MonitoringRule | None, AppError]:
        try:
            raw = await self._redis.get(f"{_RULES_PREFIX}{rule_id}")
            if not raw:
                return Ok(None)
            decoded = raw.decode() if isinstance(raw, bytes) else raw
            return Ok(MonitoringRule.from_dict(json.loads(decoded)))
        except (RedisError, ConnectionError, json.JSONDecodeError) as exc:
            logger.warning("[monitoring-rules] get_rule failed: %s", exc)
            return Err(AppError.UNAVAILABLE)

    async def save_rule(self, rule: MonitoringRule) -> Result[None, AppError]:
        try:
            await self._redis.set(
                f"{_RULES_PREFIX}{rule.id}",
                json.dumps(rule.to_dict()),
            )
            return Ok(None)
        except (RedisError, ConnectionError) as exc:
            logger.warning("[monitoring-rules] save_rule failed: %s", exc)
            return Err(AppError.UNAVAILABLE)

    async def delete_rule(self, rule_id: str) -> Result[None, AppError]:
        try:
            await self._redis.delete(f"{_RULES_PREFIX}{rule_id}")
            return Ok(None)
        except (RedisError, ConnectionError) as exc:
            logger.warning("[monitoring-rules] delete_rule failed: %s", exc)
            return Err(AppError.UNAVAILABLE)

    async def append_alert(self, alert: MonitoringAlert) -> Result[None, AppError]:
        try:
            await self._redis.lpush(_ALERTS_KEY, json.dumps(alert.to_dict()))
            await self._redis.ltrim(_ALERTS_KEY, 0, _ALERTS_MAX)
            return Ok(None)
        except (RedisError, ConnectionError) as exc:
            logger.warning("[monitoring-rules] append_alert failed: %s", exc)
            return Err(AppError.UNAVAILABLE)
