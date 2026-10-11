"""Outbound Port — Monitoring Rule Repository.

application/ports/repositories/monitoring_rule_repo.py
──────────────────────────────────────────────────────────────────────────────

B-7 (Phase 6): Pure interface for persisting and reading monitoring rules and
triggered alerts.  The admin surface currently stores rules as JSON documents
under ``bayan:monitoring:rules:*`` and alerts as entries in the
``bayan:monitoring:alerts`` Redis list; this port abstracts that storage so
clean-architecture use-cases (the evaluator) never touch Redis directly.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from domain.entities.monitoring_rule import MonitoringAlert, MonitoringRule
from shared.errors import AppError
from shared.result import Result

__all__ = ["MonitoringRuleRepo"]


@runtime_checkable
class MonitoringRuleRepo(Protocol):
    """Outbound port for monitoring rule / alert persistence."""

    async def list_rules(self) -> Result[list[MonitoringRule], AppError]:
        """Return every configured monitoring rule (enabled and disabled)."""
        ...

    async def get_rule(self, rule_id: str) -> Result[MonitoringRule | None, AppError]:
        """Return a single rule by ID, or ``None`` when it does not exist."""
        ...

    async def save_rule(self, rule: MonitoringRule) -> Result[None, AppError]:
        """Persist (insert or upsert) a monitoring rule."""
        ...

    async def delete_rule(self, rule_id: str) -> Result[None, AppError]:
        """Remove a monitoring rule by ID.  Missing rules are a no-op."""
        ...

    async def append_alert(self, alert: MonitoringAlert) -> Result[None, AppError]:
        """Record a triggered alert (prepended to the alerts list)."""
        ...
