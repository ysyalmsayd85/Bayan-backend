"""Pure domain entities for the monitoring-rule system.

domain/entities/monitoring_rule.py
──────────────────────────────────────────────────────────────────────────────

B-7 (Phase 6): Lightweight value objects describing a monitoring rule and a
triggered alert.  Only stdlib / shared-layer imports.  Rules map 1:1 to the
JSON documents the admin endpoints read/write under
``bayan:monitoring:rules:*``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class MonitoringRule:
    """A threshold rule evaluated against a named metric."""

    id: str
    name: str
    metric: str
    threshold: float
    enabled: bool = True
    last_triggered: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> MonitoringRule:
        """Build a rule from its Redis JSON representation."""
        threshold = data.get("threshold")
        threshold_f = float(threshold) if isinstance(threshold, (int, float)) else 0.0
        last = data.get("last_triggered")
        return cls(
            id=str(data.get("id", "")),
            name=str(data.get("name", "")),
            metric=str(data.get("metric", "")),
            threshold=threshold_f,
            enabled=bool(data.get("enabled", True)),
            last_triggered=str(last) if last is not None else None,
        )

    def to_dict(self) -> dict[str, object]:
        """Serialize to the stored Redis JSON document."""
        return {
            "id": self.id,
            "name": self.name,
            "metric": self.metric,
            "threshold": self.threshold,
            "enabled": self.enabled,
            "last_triggered": self.last_triggered,
        }


@dataclass(frozen=True, slots=True, kw_only=True)
class MonitoringAlert:
    """A single alert emitted when a rule's threshold is breached."""

    rule_id: str
    rule_name: str
    metric: str
    value: float
    threshold: float
    message: str
    timestamp: str

    @classmethod
    def breach(
        cls,
        rule: MonitoringRule,
        value: float,
    ) -> MonitoringAlert:
        """Construct an alert for a breached rule."""
        return cls(
            rule_id=rule.id,
            rule_name=rule.name,
            metric=rule.metric,
            value=value,
            threshold=rule.threshold,
            message=(
                f"Monitoring rule '{rule.name}' breached: "
                f"{rule.metric} = {value:.3g} exceeds threshold {rule.threshold:.3g}"
            ),
            timestamp=datetime.now(tz=UTC).isoformat(),
        )

    def to_dict(self) -> dict[str, object]:
        """Serialize for the ``bayan:monitoring:alerts`` Redis list."""
        return {
            "rule": self.rule_name,
            "rule_id": self.rule_id,
            "metric": self.metric,
            "value": self.value,
            "threshold": self.threshold,
            "message": self.message,
            "timestamp": self.timestamp,
        }
