"""Router tests for admin_monitoring_reports.py — monitoring rules/alerts.

These endpoints operate directly on ``request.app.state.redis`` (Redis
keyspace), so the tests inject an in-memory fake that implements the
small subset of the redis API surface the router uses: ``scan``, ``get``,
``set``, ``exists``, ``delete``, ``lrange``, ``llen``.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from presentation.api.routers.admin_monitoring_reports import router

RULE_KEY = "bayan:monitoring:rules:"


class FakeRedis:
    """Minimal in-memory stand-in for the redis-py surface used by the router."""

    def __init__(self) -> None:
        self._data: dict[str, bytes | str] = {}
        self._alerts: list[bytes | str] = []
        self._scan_cursor = 0

    async def scan(self, cursor: int = 0, match: str = "*", count: int = 100) -> tuple[int, list[str]]:
        import fnmatch

        matched = [k for k in self._data if fnmatch.fnmatch(k, match)]
        return (0, matched) if self._scan_cursor == 0 else (self._scan_cursor, matched)

    async def get(self, key: str) -> bytes | str | None:
        return self._data.get(key)

    async def set(self, key: str, value: str) -> None:
        self._data[key] = value

    async def exists(self, key: str) -> int:
        return 1 if key in self._data else 0

    async def delete(self, key: str) -> int:
        return 1 if self._data.pop(key, None) is not None else 0

    async def lrange(self, key: str, start: int, end: int) -> list[bytes | str]:
        return self._alerts[start : end + 1]

    async def llen(self, key: str) -> int:
        return len(self._alerts)

    def _seed_rule(self, rule_id: str, name: str, metric: str, threshold: float) -> None:
        self._data[RULE_KEY + rule_id] = json.dumps(
            {
                "id": rule_id,
                "name": name,
                "metric": metric,
                "threshold": threshold,
                "enabled": True,
                "last_triggered": None,
            }
        )

    def _seed_alert(self, payload: dict[str, Any]) -> None:
        self._alerts.append(json.dumps(payload))


@pytest.fixture
def fake_redis() -> FakeRedis:
    return FakeRedis()


@pytest.fixture
def client(fake_redis: FakeRedis) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.state.redis = fake_redis
    return TestClient(app)


class TestListMonitoringRules:
    def test_empty_when_no_rules(self, client: TestClient) -> None:
        resp = client.get("/monitoring/rules")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_lists_rules_sorted_by_name(self, client: TestClient, fake_redis: FakeRedis) -> None:
        fake_redis._seed_rule("b", "zulu", "error_rate", 0.5)
        fake_redis._seed_rule("a", "alpha", "queue_depth", 100)
        resp = client.get("/monitoring/rules")
        assert resp.status_code == 200
        data = resp.json()
        assert [r["name"] for r in data] == ["alpha", "zulu"]
        assert data[0]["metric"] == "queue_depth"

    def test_returns_empty_on_redis_error(self, client: TestClient, fake_redis: FakeRedis) -> None:
        from redis.exceptions import RedisError

        original = fake_redis.scan

        async def broken_scan(*args: Any, **kwargs: Any) -> Any:
            raise RedisError("down")

        fake_redis.scan = broken_scan  # type: ignore[method-assign]
        resp = client.get("/monitoring/rules")
        assert resp.status_code == 200
        assert resp.json() == []
        fake_redis.scan = original  # type: ignore[method-assign]


class TestCreateMonitoringRule:
    def test_creates_rule(self, client: TestClient, fake_redis: FakeRedis) -> None:
        resp = client.post(
            "/monitoring/rules",
            json={"name": "high-error", "metric": "error_rate", "threshold": 0.05, "enabled": True},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["name"] == "high-error"
        assert data["metric"] == "error_rate"
        assert data["id"]
        assert f"{RULE_KEY}{data['id']}" in fake_redis._data

    def test_updates_existing_rule_by_name(self, client: TestClient, fake_redis: FakeRedis) -> None:
        fake_redis._seed_rule("abc123", "high-error", "error_rate", 0.05)
        resp = client.post(
            "/monitoring/rules",
            json={"name": "high-error", "metric": "response_time", "threshold": 3.0, "enabled": False},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["id"] == "abc123"
        assert data["metric"] == "response_time"
        assert data["enabled"] is False

    def test_rejects_unknown_metric(self, client: TestClient, fake_redis: FakeRedis) -> None:
        resp = client.post(
            "/monitoring/rules",
            json={"name": "bad", "metric": "not-a-metric", "threshold": 1.0},
        )
        assert resp.status_code == 400


class TestDeleteMonitoringRule:
    def test_deletes_rule(self, client: TestClient, fake_redis: FakeRedis) -> None:
        fake_redis._seed_rule("abc123", "high-error", "error_rate", 0.05)
        resp = client.delete("/monitoring/rules/abc123")
        assert resp.status_code == 200
        assert fake_redis._data == {}
        assert RULE_KEY + "abc123" not in fake_redis._data

    def test_delete_missing_rule_404(self, client: TestClient, fake_redis: FakeRedis) -> None:
        resp = client.delete("/monitoring/rules/nope")
        assert resp.status_code == 404


class TestListMonitoringAlerts:
    def test_empty_alerts(self, client: TestClient) -> None:
        resp = client.get("/monitoring/alerts")
        assert resp.status_code == 200
        assert resp.json() == {"alerts": [], "total": 0}

    def test_lists_recent_alerts(self, client: TestClient, fake_redis: FakeRedis) -> None:
        fake_redis._seed_alert({"rule": "high-error", "metric": "error_rate"})
        fake_redis._seed_alert({"rule": "queue", "metric": "queue_depth"})
        resp = client.get("/monitoring/alerts")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 2
        assert data["alerts"][0]["rule"] == "high-error"
