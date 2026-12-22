"""Tests for presentation/api/routers/admin_system_health.py — System health endpoints."""

from __future__ import annotations

import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from presentation.api.auth import override_admin_permissions
from presentation.api.routers.admin_system_health import router


@pytest.fixture
def app() -> FastAPI:
    app = FastAPI()
    app.include_router(router)
    override_admin_permissions(app, lambda: None)
    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


def _make_request(app: FastAPI = None) -> Request:
    """Create a minimal fake Request with app.state.redis."""
    if app is None:
        app = FastAPI()
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/health",
        "app": app,
    }
    return Request(scope)


class TestSystemConfig:
    def test_config_returns_safe_fields(self, client: TestClient) -> None:
        resp = client.get("/config")

        assert resp.status_code == 200
        data = resp.json()
        assert "app_name" in data
        assert "version" in data
        assert "storage_backend" in data


class TestSystemHealth:
    @patch("presentation.api.routers.admin_system_health.get_async_session_factory")
    def test_health_healthy(self, mock_factory: MagicMock) -> None:
        mock_session = AsyncMock()
        mock_session.execute = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)
        mock_factory.return_value = MagicMock(return_value=mock_session)

        mock_redis = AsyncMock()
        mock_redis.ping = AsyncMock()

        app = FastAPI()
        app.include_router(router)
        override_admin_permissions(app, lambda: None)
        app.state.redis = mock_redis

        req = _make_request(app)
        from starlette.testclient import TestClient

        with TestClient(app) as c:
            # Override the request by making the call through the app directly
            pass

        # Use TestClient which properly sets up request.app.state
        client = TestClient(app)
        resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "healthy"
        assert len(data["services"]) == 2

    @patch("presentation.api.routers.admin_system_health.get_async_session_factory")
    def test_health_db_down(self, mock_factory: MagicMock) -> None:
        from sqlalchemy.exc import OperationalError

        mock_factory.side_effect = OperationalError("connection refused", {}, None)

        app = FastAPI()
        app.include_router(router)
        override_admin_permissions(app, lambda: None)
        app.state.redis = AsyncMock(ping=AsyncMock())

        client = TestClient(app)
        resp = client.get("/health")
        data = resp.json()
        assert data["status"] == "degraded"

    def test_health_no_redis(self) -> None:
        """Redis not configured → degraded."""
        mock_factory = MagicMock()
        mock_session = AsyncMock()
        mock_session.execute = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)
        mock_factory.return_value = MagicMock(return_value=mock_session)

        with patch("presentation.api.routers.admin_system_health.get_async_session_factory", mock_factory):
            app = FastAPI()
            app.include_router(router)
            override_admin_permissions(app, lambda: None)
            app.state = MagicMock()
            app.state.redis = None

            client = TestClient(app)
            resp = client.get("/health")
            data = resp.json()
            assert data["status"] == "degraded"


class TestSystemMetrics:
    """``/metrics`` must degrade to nulls when psutil is unavailable.

    ``psutil`` is an optional dependency: it is not declared in ``pyproject.toml``
    and must not be importable in a clean install. Every field of
    ``SystemMetricsOut`` is nullable precisely so this endpoint can still answer.
    """

    def test_metrics_succeeds_without_psutil(self) -> None:
        app = FastAPI()
        app.include_router(router)
        override_admin_permissions(app, lambda: None)
        app.state.redis = None

        real_import = __builtins__["__import__"] if isinstance(__builtins__, dict) else __builtins__.__import__

        def _blocking_import(name: str, *args: object, **kwargs: object) -> object:
            if name == "psutil":
                raise ModuleNotFoundError("No module named 'psutil'")
            return real_import(name, *args, **kwargs)  # type: ignore[arg-type]

        with patch("builtins.__import__", side_effect=_blocking_import):
            resp = TestClient(app).get("/metrics")

        assert resp.status_code == 200
        data = resp.json()
        assert data["cpu_percent"] is None
        assert data["memory_used_mb"] is None
        assert data["memory_total_mb"] is None
        assert data["memory_percent"] is None
        assert data["process_threads"] is None
        assert data["process_resident_mb"] is None

    def test_metrics_reports_psutil_values_when_available(self) -> None:
        pytest.importorskip("psutil")
        app = FastAPI()
        app.include_router(router)
        override_admin_permissions(app, lambda: None)
        app.state.redis = None

        resp = TestClient(app).get("/metrics")

        assert resp.status_code == 200
        data = resp.json()
        assert data["cpu_percent"] is not None
        assert data["memory_total_mb"] is not None
        assert data["process_threads"] is not None
