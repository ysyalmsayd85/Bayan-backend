"""Tests for presentation/api/routers/admin_system_ops.py — System operations endpoints."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from presentation.api.auth import override_admin_permissions
from presentation.api.routers.admin_system_ops import router


@pytest.fixture
def app() -> FastAPI:
    app = FastAPI()
    app.include_router(router)
    override_admin_permissions(app, lambda: None)
    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


class TestServicesList:
    def test_services_list_no_redis(self) -> None:
        app = FastAPI()
        app.include_router(router)
        override_admin_permissions(app, lambda: None)
        app.state = MagicMock()
        app.state.redis = None

        client = TestClient(app)
        resp = client.get("/services")
        assert resp.status_code == 200
        data = resp.json()
        assert data["services"] == []

    def test_services_list_with_redis(self) -> None:
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=None)

        app = FastAPI()
        app.include_router(router)
        override_admin_permissions(app, lambda: None)
        app.state.redis = mock_redis

        client = TestClient(app)
        resp = client.get("/services")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["services"]) == 5
        for svc in data["services"]:
            assert svc["enabled"] is True


class TestToggleService:
    def test_toggle_service(self) -> None:
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=None)
        mock_redis.set = AsyncMock()
        mock_redis.lpush = AsyncMock()
        mock_redis.ltrim = AsyncMock()

        app = FastAPI()
        app.include_router(router)
        override_admin_permissions(app, lambda: None)
        app.state.redis = mock_redis

        client = TestClient(app)
        resp = client.post("/services/scraper/toggle")
        assert resp.status_code == 200
        data = resp.json()
        assert data["name"] == "scraper"
        assert data["enabled"] is False
        mock_redis.set.assert_called_once_with("bayan:service:scraper:enabled", "false")

    def test_toggle_service_no_redis(self) -> None:
        app = FastAPI()
        app.include_router(router)
        override_admin_permissions(app, lambda: None)
        app.state = MagicMock()
        app.state.redis = None

        client = TestClient(app)
        resp = client.post("/services/scraper/toggle")
        assert resp.status_code == 503


class TestStorageInfo:
    def test_storage_info(self) -> None:
        app = FastAPI()
        app.include_router(router)
        override_admin_permissions(app, lambda: None)

        client = TestClient(app)
        resp = client.get("/storage")
        assert resp.status_code == 200
        data = resp.json()
        assert "total_gb" in data
        assert "used_gb" in data
        assert "free_gb" in data
        assert "percent_used" in data


class TestJobStats:
    @patch("presentation.api.routers.admin_system_ops.get_async_session_factory")
    def test_jobs_stats(self, mock_factory: MagicMock) -> None:
        mock_session = AsyncMock()
        mock_result = MagicMock()
        mock_result.all.return_value = [
            MagicMock(status="pending", cnt=3),
            MagicMock(status="completed", cnt=10),
            MagicMock(status="failed", cnt=2),
        ]
        mock_session.execute = AsyncMock(return_value=mock_result)
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)
        mock_factory.return_value = MagicMock(return_value=mock_session)

        app = FastAPI()
        app.include_router(router)
        override_admin_permissions(app, lambda: None)

        client = TestClient(app)
        resp = client.get("/jobs")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 15
        assert data["by_status"]["pending"] == 3
        assert data["by_status"]["completed"] == 10
        assert data["by_status"]["failed"] == 2

    @patch("presentation.api.routers.admin_system_ops.get_async_session_factory")
    def test_jobs_stats_db_error(self, mock_factory: MagicMock) -> None:
        from sqlalchemy.exc import OperationalError

        mock_factory.side_effect = OperationalError("connection refused", {}, None)

        app = FastAPI()
        app.include_router(router)
        override_admin_permissions(app, lambda: None)

        client = TestClient(app)
        resp = client.get("/jobs")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 0
        assert data["by_status"] == {}


class TestAuditStats:
    @patch("presentation.api.routers.admin_system_ops.get_async_session_factory")
    def test_audit_stats(self, mock_factory: MagicMock) -> None:
        mock_session = AsyncMock()
        mock_total = MagicMock()
        mock_total.scalar.return_value = 42
        mock_events_today = MagicMock()
        mock_events_today.scalar.return_value = 10
        mock_top = MagicMock()
        mock_top.all.return_value = [
            MagicMock(action="login", cnt=20),
            MagicMock(action="view_book", cnt=15),
        ]
        mock_recent = MagicMock()
        mock_recent.all.return_value = []
        mock_session.execute = AsyncMock(side_effect=[mock_total, mock_events_today, mock_top, mock_recent])
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)
        mock_factory.return_value = MagicMock(return_value=mock_session)

        app = FastAPI()
        app.include_router(router)
        override_admin_permissions(app, lambda: None)

        client = TestClient(app)
        resp = client.get("/audit-stats")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_events"] == 42
        assert len(data["top_actions"]) == 2


class TestIngestionStats:
    @patch("presentation.api.routers.admin_system_ops.get_async_session_factory")
    def test_ingestion_stats(self, mock_factory: MagicMock) -> None:
        mock_session = AsyncMock()
        mock_result = MagicMock()
        mock_result.all.return_value = [
            MagicMock(status="completed", cnt=50, avg_duration_s=12.5),
            MagicMock(status="failed", cnt=5, avg_duration_s=None),
        ]
        mock_session.execute = AsyncMock(return_value=mock_result)
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)
        mock_factory.return_value = MagicMock(return_value=mock_session)

        app = FastAPI()
        app.include_router(router)
        override_admin_permissions(app, lambda: None)

        client = TestClient(app)
        resp = client.get("/ingestion-stats")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_jobs"] == 55
        assert data["completed"] == 50
        assert data["failed"] == 5


class TestMaintenance:
    @patch("presentation.api.routers.admin_system_ops.get_async_session_factory")
    def test_purge_failed_jobs(self, mock_factory: MagicMock) -> None:
        mock_session = AsyncMock()
        mock_result = MagicMock()
        mock_result.rowcount = 3
        mock_session.execute = AsyncMock(return_value=mock_result)
        mock_session.commit = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)
        mock_factory.return_value = MagicMock(return_value=mock_session)

        app = FastAPI()
        app.include_router(router)
        override_admin_permissions(app, lambda: None)

        client = TestClient(app)
        resp = client.post("/maintenance/purge-failed-jobs")
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["details"]["count"] == 3

    @patch("presentation.api.routers.admin_system_ops.get_async_session_factory")
    def test_cleanup_sessions(self, mock_factory: MagicMock) -> None:
        mock_session = AsyncMock()
        mock_result = MagicMock()
        mock_result.rowcount = 5
        mock_session.execute = AsyncMock(return_value=mock_result)
        mock_session.commit = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)
        mock_factory.return_value = MagicMock(return_value=mock_session)

        app = FastAPI()
        app.include_router(router)
        override_admin_permissions(app, lambda: None)

        client = TestClient(app)
        resp = client.post("/maintenance/cleanup-sessions")
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["details"]["count"] == 5

    @patch("presentation.api.routers.admin_system_ops.get_async_session_factory")
    def test_vacuum_db(self, mock_factory: MagicMock) -> None:
        mock_session = AsyncMock()
        mock_session.execute = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)
        mock_factory.return_value = MagicMock(return_value=mock_session)

        app = FastAPI()
        app.include_router(router)
        override_admin_permissions(app, lambda: None)

        client = TestClient(app)
        resp = client.post("/maintenance/vacuum-db")
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True

    @patch("presentation.api.routers.admin_system_ops.get_async_session_factory")
    def test_rebuild_search_index(self, mock_factory: MagicMock) -> None:
        mock_session = AsyncMock()
        mock_session.execute = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)
        mock_factory.return_value = MagicMock(return_value=mock_session)

        app = FastAPI()
        app.include_router(router)
        override_admin_permissions(app, lambda: None)

        client = TestClient(app)
        resp = client.post("/maintenance/rebuild-search-index")
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True


class TestStatsOverview:
    @patch("presentation.api.routers.admin_system_ops.get_async_session_factory")
    def test_stats_overview(self, mock_factory: MagicMock) -> None:
        mock_session = AsyncMock()

        scalars = [100, 500, 50, 200, 5, 10, 15, 3]
        mock_results = []
        for val in scalars:
            r = MagicMock()
            r.scalar.return_value = val
            mock_results.append(r)

        mock_session.execute = AsyncMock(side_effect=mock_results)
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)
        mock_factory.return_value = MagicMock(return_value=mock_session)

        app = FastAPI()
        app.include_router(router)
        override_admin_permissions(app, lambda: None)

        client = TestClient(app)
        resp = client.get("/stats-overview")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_users"] == 100
        assert data["total_books"] == 500
        assert data["total_reviews"] == 50
        assert data["total_requests"] == 200
        assert data["new_users_today"] == 5
        assert data["books_added_today"] == 10
        assert data["active_sessions"] == 15
        assert data["queue_depth"] == 3
