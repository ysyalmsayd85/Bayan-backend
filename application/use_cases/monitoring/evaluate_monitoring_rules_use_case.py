"""EvaluateMonitoringRulesUseCase — background monitoring-rule evaluator.

application/use_cases/monitoring/evaluate_monitoring_rules_use_case.py
──────────────────────────────────────────────────────────────────────────────

B-7 (Phase 6): Reads every configured monitoring rule, fetches the current
value of each rule's metric, and emits an alert whenever an enabled rule's
threshold is breached.  Rules whose metric value is unavailable are skipped
(no alert is fabricated).  Does not modify rule definitions.

Architecture Guard — depends only on Port interfaces injected via ``__init__``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace

from application.ports.external.monitoring_metric_port import MonitoringMetricPort
from application.ports.repositories.monitoring_rule_repo import MonitoringRuleRepo
from domain.entities.monitoring_rule import MonitoringAlert
from shared.errors import AppError
from shared.result import Err, Ok, Result

logger = logging.getLogger("bayan.monitoring.evaluator")

__all__ = ["EvaluateMonitoringRulesUseCase", "EvaluationReport"]


@dataclass(frozen=True)
class EvaluationReport:
    """Summary of a single evaluation cycle."""

    rules_evaluated: int = 0
    alerts_emitted: int = 0


class EvaluateMonitoringRulesUseCase:
    """Evaluate all monitoring rules and emit alerts for breaches."""

    def __init__(
        self,
        rules_repo: MonitoringRuleRepo,
        metric_reader: MonitoringMetricPort,
    ) -> None:
        """Inject the rule repository and the metric reader."""
        self._rules = rules_repo
        self._metrics = metric_reader

    async def __call__(self) -> Result[EvaluationReport, AppError]:
        """Run one full evaluation cycle.

        Returns
        -------
        ``Ok(EvaluationReport)``
            The number of rules evaluated (those with an available metric
            value) and alerts emitted.
        ``Err(AppError.UNAVAILABLE)``
            The rule store could not be read (transient Redis outage).
        """
        rules_result = await self._rules.list_rules()
        if isinstance(rules_result, Err):
            return Err(rules_result.unwrap_err())

        evaluated = 0
        alerts = 0
        for rule in rules_result.unwrap():
            if not rule.enabled:
                continue
            value = await self._metrics.read_metric(rule.metric)
            if value is None:
                logger.debug(
                    "[monitoring] rule=%s metric=%s value unavailable — skipping",
                    rule.name,
                    rule.metric,
                )
                continue
            evaluated += 1
            if value > rule.threshold:
                alert = MonitoringAlert.breach(rule, value)
                write = await self._rules.append_alert(alert)
                if isinstance(write, Err):
                    logger.warning(
                        "[monitoring] failed to persist alert for rule=%s: %s",
                        rule.name,
                        write.unwrap_err(),
                    )
                    continue
                alerts += 1
                logger.warning("[monitoring] ALERT: %s", alert.message)

                # Persist the breach timestamp back onto the rule so the
                # dashboard shows when it last fired.
                updated = replace(rule, last_triggered=alert.timestamp)
                await self._rules.save_rule(updated)

        return Ok(EvaluationReport(rules_evaluated=evaluated, alerts_emitted=alerts))
