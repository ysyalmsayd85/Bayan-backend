"""Tests for presentation/api/routers/admin_backup_routes.py — Backup management endpoints."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from presentation.api.auth import override_admin_permissions
from presentation.api.routers.admin_backup_routes import router, validate_backup_name


@pytest.fixture
def app() -> FastAPI:
    a = FastAPI()
    a.include_router(router)
    override_admin_permissions(a, lambda: None)
    override_admin_permissions(a, lambda: None)
    return a


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


class TestBackupStatus:
    def test_backup_status_no_redis_no_backups(self, tmp_path: Path) -> None:
        empty_dir = str(tmp_path / "empty_backups")
        os.makedirs(empty_dir, exist_ok=True)

        with patch("presentation.api.routers.admin_backup_routes._get_backup_dir", return_value=empty_dir):
            app = FastAPI()
            app.include_router(router)
            override_admin_permissions(app, lambda: None)
            app.state.redis = None

            client = TestClient(app)
            resp = client.get("/backup/status")

            assert resp.status_code == 200
            data = resp.json()
            assert data["auto_backup_enabled"] is False
            assert data["backup_frequency"] is None
            assert data["last_backup"] is None
            assert data["available_backups"] == []

    def test_backup_status_with_redis_auto_enabled(self, tmp_path: Path) -> None:
        empty_dir = str(tmp_path / "empty_backups")
        os.makedirs(empty_dir, exist_ok=True)

        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(
            side_effect=[
                b"true",
                b"daily",
            ]
        )

        with patch("presentation.api.routers.admin_backup_routes._get_backup_dir", return_value=empty_dir):
            app = FastAPI()
            app.include_router(router)
            override_admin_permissions(app, lambda: None)
            app.state.redis = mock_redis

            client = TestClient(app)
            resp = client.get("/backup/status")

            assert resp.status_code == 200
            data = resp.json()
            assert data["auto_backup_enabled"] is True
            assert data["backup_frequency"] == "daily"
            assert data["available_backups"] == []

    def test_backup_status_with_backups_on_disk(self, tmp_path: Path) -> None:
        backup_dir = str(tmp_path / "backups")
        os.makedirs(backup_dir, exist_ok=True)

        for name in ["bayan_backup_20260101_120000.dump", "bayan_backup_20251231_110000.sql"]:
            fpath = os.path.join(backup_dir, name)
            with open(fpath, "wb") as f:
                f.write(b"\x00" * 2048)

        with patch("presentation.api.routers.admin_backup_routes._get_backup_dir", return_value=backup_dir):
            app = FastAPI()
            app.include_router(router)
            override_admin_permissions(app, lambda: None)
            app.state.redis = None

            client = TestClient(app)
            resp = client.get("/backup/status")

            assert resp.status_code == 200
            data = resp.json()
            assert len(data["available_backups"]) == 2
            assert data["last_backup"] is not None
            assert data["backup_size_mb"] is not None
            assert data["backup_location"] is not None
            names = [b["name"] for b in data["available_backups"]]
            assert "bayan_backup_20260101_120000.dump" in names
            assert "bayan_backup_20251231_110000.sql" in names


class TestToggleAutoBackup:
    def test_toggle_auto_backup(self) -> None:
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=b"false")
        mock_redis.set = AsyncMock()
        mock_redis.lpush = AsyncMock()
        mock_redis.ltrim = AsyncMock()

        app = FastAPI()
        app.include_router(router)
        override_admin_permissions(app, lambda: None)
        app.state.redis = mock_redis

        client = TestClient(app)
        resp = client.post("/backup/toggle-auto")

        assert resp.status_code == 200
        data = resp.json()
        assert data["enabled"] is True
        assert "enabled" in data["message"]
        mock_redis.set.assert_called_once_with("bayan:backup:auto_enabled", "true")

    def test_toggle_auto_no_redis(self) -> None:
        app = FastAPI()
        app.include_router(router)
        override_admin_permissions(app, lambda: None)
        app.state.redis = None

        client = TestClient(app)
        resp = client.post("/backup/toggle-auto")

        assert resp.status_code == 503


class TestValidateBackupName:
    def test_validate_backup_name_valid(self) -> None:
        for name in [
            "backup.dump",
            "my_backup_2026.sql",
            "archive-20260101.pgdump",
            "test123.dump",
            "a.b.dump",
        ]:
            assert validate_backup_name(name) == name

    def test_validate_backup_name_invalid(self) -> None:
        for name in [
            "../../etc/passwd",
            "../secret.sql",
            "/etc/passwd.dump",
            "backup;rm -rf /",
            "backup`whoami`.dump",
            "backup name.dump",
            "backup\0.dump",
            "empty",
        ]:
            with pytest.raises(ValueError, match="Invalid backup name"):
                validate_backup_name(name)


class TestDownloadBackup:
    def test_download_backup_not_found(self, tmp_path: Path) -> None:
        empty_dir = str(tmp_path / "no_backups")
        os.makedirs(empty_dir, exist_ok=True)

        with patch("presentation.api.routers.admin_backup_routes._get_backup_dir", return_value=empty_dir):
            app = FastAPI()
            app.include_router(router)
            override_admin_permissions(app, lambda: None)
            app.state.redis = None

            client = TestClient(app)
            resp = client.get("/backup/download/nonexistent.dump")

            assert resp.status_code == 404


class TestRestoreBackup:
    def test_restore_backup_not_found(self, tmp_path: Path) -> None:
        empty_dir = str(tmp_path / "no_backups")
        os.makedirs(empty_dir, exist_ok=True)

        with patch("presentation.api.routers.admin_backup_routes._get_backup_dir", return_value=empty_dir):
            app = FastAPI()
            app.include_router(router)
            override_admin_permissions(app, lambda: None)
            app.state.redis = None

            client = TestClient(app)
            resp = client.post("/backup/restore/nonexistent.dump")

            assert resp.status_code == 404


class TestCreateBackup:
    def test_create_backup_invalid_name(self, tmp_path: Path) -> None:
        backup_dir = str(tmp_path / "backups")
        os.makedirs(backup_dir, exist_ok=True)

        with (
            patch("presentation.api.routers.admin_backup_routes._get_backup_dir", return_value=backup_dir),
            patch(
                "presentation.api.routers.admin_backup_routes._parse_database_url",
                return_value={
                    "user": "test",
                    "password": "test",
                    "host": "localhost",
                    "port": "5432",
                    "database": "testdb",
                },
            ),
        ):
            app = FastAPI()
            app.include_router(router)
            override_admin_permissions(app, lambda: None)
            app.state.redis = None

            client = TestClient(app)
            resp = client.post(
                "/backup/create",
                json={"backup_name": "../../etc/passwd.dump"},
            )

            assert resp.status_code == 200
            data = resp.json()
            assert data["success"] is False
            assert "ValueError" in data["message"] or "Invalid" in data["message"]

    def test_create_backup_success(self, tmp_path: Path) -> None:
        backup_dir = str(tmp_path / "backups")
        os.makedirs(backup_dir, exist_ok=True)

        mock_proc = AsyncMock()
        mock_proc.returncode = 0
        mock_proc.communicate = AsyncMock(return_value=(b"", b""))
        mock_proc.wait = AsyncMock(return_value=0)

        mock_redis = AsyncMock()
        mock_redis.lpush = AsyncMock()
        mock_redis.ltrim = AsyncMock()

        with (
            patch("presentation.api.routers.admin_backup_routes._get_backup_dir", return_value=backup_dir),
            patch(
                "presentation.api.routers.admin_backup_routes._parse_database_url",
                return_value={
                    "user": "test",
                    "password": "test",
                    "host": "localhost",
                    "port": "5432",
                    "database": "testdb",
                },
            ),
            patch("asyncio.create_subprocess_exec", new_callable=AsyncMock, return_value=mock_proc),
        ):
            app = FastAPI()
            app.include_router(router)
            override_admin_permissions(app, lambda: None)
            app.state.redis = mock_redis

            client = TestClient(app)
            resp = client.post(
                "/backup/create",
                json={"backup_name": "my_backup.dump"},
            )

            assert resp.status_code == 200
            data = resp.json()
            assert data["success"] is True
            assert data["backup_name"] == "my_backup.dump"

    def test_create_backup_pg_dump_failure(self, tmp_path: Path) -> None:
        backup_dir = str(tmp_path / "backups")
        os.makedirs(backup_dir, exist_ok=True)

        mock_proc = AsyncMock()
        mock_proc.returncode = 1
        mock_proc.communicate = AsyncMock(return_value=(b"", b"pg_dump: error"))
        mock_proc.wait = AsyncMock(return_value=1)

        with (
            patch("presentation.api.routers.admin_backup_routes._get_backup_dir", return_value=backup_dir),
            patch(
                "presentation.api.routers.admin_backup_routes._parse_database_url",
                return_value={
                    "user": "test",
                    "password": "test",
                    "host": "localhost",
                    "port": "5432",
                    "database": "testdb",
                },
            ),
            patch("asyncio.create_subprocess_exec", new_callable=AsyncMock, return_value=mock_proc),
        ):
            app = FastAPI()
            app.include_router(router)
            override_admin_permissions(app, lambda: None)
            app.state.redis = None

            client = TestClient(app)
            resp = client.post(
                "/backup/create",
                json={"backup_name": "my_backup.dump"},
            )

            assert resp.status_code == 200
            data = resp.json()
            assert data["success"] is False
            assert "pg_dump" in data["message"]
