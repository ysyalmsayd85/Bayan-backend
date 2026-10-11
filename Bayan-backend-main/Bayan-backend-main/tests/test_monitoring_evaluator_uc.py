"""Tests for the B-7 monitoring rule evaluator use case."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from application.use_cases.monitoring.evaluate_monitoring_rules_use_case import (
    EvaluateMonitoringRulesUseCase,
)
from domain.entities.monitoring_rule import MonitoringAlert, MonitoringRule
from shared.result import Err, Ok


@pytest.fixture
def rules_repo() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def metric_reader() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def use_case(rules_repo: AsyncMock, metric_reader: AsyncMock) -> EvaluateMonitoringRulesUseCase:
    return EvaluateMonitoringRulesUseCase(rules_repo, metric_reader)


def _rule(**overrides: object) -> MonitoringRule:
    base: dict[str, object] = {
        "id": "r1",
        "name": "Queue Too Deep",
        "metric": "queue_depth",
        "threshold": 100,
        "enabled": True,
    }
    base.update(overrides)
    return MonitoringRule(**base)


class TestEvaluate:
    async def test_emits_alert_on_breach(
        self, use_case: EvaluateMonitoringRulesUseCase, rules_repo: AsyncMock, metric_reader: AsyncMock
    ) -> None:
        rules_repo.list_rules.return_value = Ok([_rule(threshold=10)])
        metric_reader.read_metric.return_value = 50.0
        rules_repo.append_alert.return_value = Ok(None)
        rules_repo.save_rule.return_value = Ok(None)

        result = await use_case()
        assert result.is_ok()
        report = result.unwrap()
        assert report.alerts_emitted == 1
        assert report.rules_evaluated == 1

        # The alert payload must reference the breached rule.
        alert: MonitoringAlert = rules_repo.append_alert.call_args.args[0]
        assert alert.rule_id == "r1"
        assert alert.value == 50.0

    async def test_no_alert_when_under_threshold(
        self, use_case: EvaluateMonitoringRulesUseCase, rules_repo: AsyncMock, metric_reader: AsyncMock
    ) -> None:
        rules_repo.list_rules.return_value = Ok([_rule(threshold=100)])
        metric_reader.read_metric.return_value = 50.0

        result = await use_case()
        assert result.is_ok()
        assert result.unwrap().alerts_emitted == 0
        rules_repo.append_alert.assert_not_called()

    async def test_skips_disabled_rules(
        self, use_case: EvaluateMonitoringRulesUseCase, rules_repo: AsyncMock, metric_reader: AsyncMock
    ) -> None:
        rules_repo.list_rules.return_value = Ok([_rule(enabled=False)])
        result = await use_case()
        assert result.is_ok()
        assert result.unwrap().rules_evaluated == 0
        metric_reader.read_metric.assert_not_called()

    async def test_skips_unavailable_metric(
        self, use_case: EvaluateMonitoringRulesUseCase, rules_repo: AsyncMock, metric_reader: AsyncMock
    ) -> None:
        rules_repo.list_rules.return_value = Ok([_rule()])
        metric_reader.read_metric.return_value = None
        result = await use_case()
        assert result.is_ok()
        assert result.unwrap().rules_evaluated == 0
        rules_repo.append_alert.assert_not_called()

    async def test_propagates_list_rules_error(
        self, use_case: EvaluateMonitoringRulesUseCase, rules_repo: AsyncMock
    ) -> None:
        rules_repo.list_rules.return_value = Err(...)
        result = await use_case()
        assert result.is_err()

    async def test_continues_on_alert_write_failure(
        self, use_case: EvaluateMonitoringRulesUseCase, rules_repo: AsyncMock, metric_reader: AsyncMock
    ) -> None:
        rules_repo.list_rules.return_value = Ok([_rule(threshold=10)])
        metric_reader.read_metric.return_value = 20.0
        rules_repo.append_alert.return_value = Err(...)

        result = await use_case()
        assert result.is_ok()
        assert result.unwrap().alerts_emitted == 0


class TestMonitoringRuleMapping:
    def test_from_dict_round_trip(self) -> None:
        data = {
            "id": "abc",
            "name": "CPU",
            "metric": "memory_usage",
            "threshold": 90.0,
            "enabled": True,
            "last_triggered": None,
        }
        rule = MonitoringRule.from_dict(data)
        assert rule.metric == "memory_usage"
        assert rule.to_dict()["id"] == "abc"

    def test_breach_alert(self) -> None:
        rule = _rule(threshold=10)
        alert = MonitoringAlert.breach(rule, 15.0)
        assert alert.value == 15.0
        assert "Queue Too Deep" in alert.message
        assert alert.timestamp
