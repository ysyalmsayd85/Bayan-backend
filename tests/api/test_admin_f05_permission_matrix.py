from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.ports.external.jwt_port import JwtPort
from application.use_cases.auth.check_permission_use_case import (
    CheckPermissionOutput,
    CheckPermissionUseCase,
)
from presentation.api.auth import require_admin_permission
from presentation.api.routers import admin_books_router, admin_router, admin_system_router, rbac_router
from shared.result import Ok

TEST_USER_ID = "00000000-0000-4000-8000-000000000001"


class _FakeContainer:
    def __init__(self, granted: set[str]) -> None:
        self._granted = granted
        jwt_port = AsyncMock(spec=JwtPort)
        jwt_port.verify_access_token.return_value = SimpleNamespace(sub=TEST_USER_ID)

        async def _check(inp) -> Ok:
            return Ok(CheckPermissionOutput(has_permission=inp.permission_code in self._granted))

        self._check = _check
        self._jwt_port = jwt_port

    def resolve(self, key: type):
        if key is JwtPort:
            return self._jwt_port
        if key is CheckPermissionUseCase:
            return self._check
        raise KeyError(key)


@pytest.fixture(autouse=True)
def _no_admin_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ADMIN_API_KEY", raising=False)
    monkeypatch.setenv("JWT_SECRET_KEY", "test_jwt_secret_key_32_chars_long!!")
    from config.settings import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _app(granted: set[str]) -> FastAPI:
    app = FastAPI()
    app.state.deps = _FakeContainer(granted)
    app.include_router(admin_router.router)
    app.include_router(admin_books_router.router)
    app.include_router(admin_system_router.router)
    app.include_router(rbac_router.router)
    return app


def _headers() -> dict[str, str]:
    return {"Authorization": "Bearer jwt.access.token"}


@pytest.mark.parametrize(
    ("method", "path", "required_any"),
    [
        ("GET", "/admin/stats", {"admin.stats"}),
        ("GET", "/admin/audit-log", {"admin.audit", "admin.users"}),
        ("GET", "/admin/users", {"admin.users", "user.manage"}),
        ("POST", "/admin/users/u1/toggle-status", {"admin.users", "user.manage"}),
        ("POST", "/admin/users/u1/toggle-admin", {"role.manage", "admin.users"}),
        ("GET", "/admin/admin-users", {"admin.users", "role.manage"}),
        ("GET", "/admin/requests", {"admin.requests", "book.fulfill"}),
        ("POST", "/admin/books/upload-urls", {"admin.books", "book.upload"}),
        ("POST", "/admin/books/ingest", {"admin.books", "book.upload"}),
        ("GET", "/admin/books/ingest-jobs", {"admin.books", "book.upload"}),
        ("PUT", "/admin/books/ingest-jobs/j1", {"admin.books", "book.edit"}),
        ("POST", "/admin/books/ingest-jobs/j1/retry", {"admin.books", "book.upload"}),
        ("DELETE", "/admin/books/ingest-jobs/j1", {"admin.books", "book.delete"}),
        ("DELETE", "/admin/books/42", {"admin.books", "book.delete"}),
        ("POST", "/admin/system/backup/create", {"admin.backup"}),
        ("GET", "/admin/system/backup/status", {"admin.backup"}),
        ("POST", "/admin/system/maintenance/vacuum-db", {"admin.system", "admin.maintenance"}),
        ("GET", "/admin/system/monitoring/rules", {"admin.monitoring"}),
        ("GET", "/admin/system/metrics", {"admin.system", "admin.monitoring"}),
        ("POST", "/admin/roles/assign", {"role.manage", "admin.users"}),
    ],
)
def test_stats_only_admin_is_denied_all_non_stats_admin_actions(method: str, path: str, required_any: set[str]) -> None:
    assert "admin.stats" not in required_any, f"endpoint {path} should not be stats-only"
    client = TestClient(_app({"admin.stats"}))
    resp = client.request(method, path, headers=_headers(), json={})
    assert resp.status_code == 401, f"{method} {path} allowed stats-only admin"


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/admin/users"),
        ("GET", "/admin/audit-log"),
        ("POST", "/admin/system/backup/create"),
        ("POST", "/admin/system/maintenance/vacuum-db"),
        ("GET", "/admin/stats"),
        ("POST", "/admin/roles/assign"),
    ],
)
def test_books_admin_is_denied_non_book_actions(method: str, path: str) -> None:
    client = TestClient(_app({"admin.books", "book.upload", "book.edit", "book.delete"}))
    resp = client.request(method, path, headers=_headers(), json={})
    assert resp.status_code == 401, f"{method} {path} allowed books-only admin"


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/admin/stats"),
        ("GET", "/admin/users"),
        ("POST", "/admin/books/ingest"),
        ("POST", "/admin/system/maintenance/vacuum-db"),
        ("POST", "/admin/roles/assign"),
    ],
)
def test_backup_admin_is_denied_non_backup_actions(method: str, path: str) -> None:
    client = TestClient(_app({"admin.backup"}))
    resp = client.request(method, path, headers=_headers(), json={})
    assert resp.status_code == 401, f"{method} {path} allowed backup-only admin"


def test_backup_restore_requires_super_admin_permission() -> None:
    client = TestClient(_app({"admin.backup"}))
    resp = client.post("/admin/system/backup/restore/ok.dump", headers=_headers())
    assert resp.status_code == 401


def test_non_admin_and_revoked_session_are_denied() -> None:
    for granted in (set(), {"book.view"}):
        client = TestClient(_app(granted))
        for path in ("/admin/stats", "/admin/users", "/admin/books/ingest-jobs"):
            assert client.get(path, headers=_headers()).status_code == 401


def test_stats_admin_can_view_stats() -> None:
    client = TestClient(_app({"admin.stats"}))
    resp = client.get("/admin/stats", headers=_headers())
    assert resp.status_code != 401


def test_no_admin_route_relies_on_broad_admin_stats_gate() -> None:
    app = _app({"admin.stats"})

    def _walk(routes: object) -> None:
        for route in routes or []:
            for dep in getattr(route, "dependencies", []) or []:
                call = getattr(dep, "dependency", None) or getattr(dep, "call", None)
                if getattr(call, "is_admin_permission_dep", False):
                    codes = getattr(call, "permission_codes", ())
                    assert codes != ("admin.stats",), getattr(route, "path", None)
            _walk(getattr(route, "original_router", None) and getattr(route.original_router, "routes", None))
            _walk(getattr(route, "routes", None))

    _walk(app.routes)
