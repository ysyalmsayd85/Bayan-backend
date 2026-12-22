"""Tests for presentation/api/routers/admin_user_mgmt_routes.py — admin control room.

Covers the admin-room role assign/revoke path, where the HTTP payload carries a
role *slug* while the assign/revoke use cases are keyed by numeric role id, plus
the presence/permissions read-back queries (both must read ``user_accounts``,
the table that actually holds accounts — the legacy ``users`` table has no
``email``/``name`` columns and is empty in a migrated database).
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from presentation.api.auth import override_admin_permissions, require_admin_any
from presentation.api.dependencies import (
    get_assign_role_use_case,
    get_revoke_role_use_case,
    get_role_repo,
)
from presentation.api.routers import admin_user_mgmt_routes
from presentation.api.routers.admin_user_mgmt_routes import router
from shared.errors import AppError
from shared.result import Err, Ok

USER_ID = "9ba7a99819164a5ba90827c80c566521"
EMAIL = "e2e-admin@example.com"


def _role(role_id: int = 1, slug: str = "super_admin") -> MagicMock:
    role = MagicMock()
    role.id = role_id
    role.slug = slug
    role.name = "Super Admin"
    return role


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[require_admin_any] = lambda: None
    override_admin_permissions(app, lambda: None)
    return TestClient(app)


class TestAssignRole:
    def test_assign_resolves_slug_to_role_id(self, client: TestClient) -> None:
        """A slug payload must be resolved to a numeric RoleId before assignment."""
        role_repo = MagicMock()
        role_repo.get_by_slug = AsyncMock(return_value=Ok(_role(role_id=7)))

        assign_uc = AsyncMock()
        assign_uc.return_value = Ok(MagicMock(was_assigned=True))

        app = client.app
        app.dependency_overrides[get_role_repo] = lambda: role_repo
        app.dependency_overrides[get_assign_role_use_case] = lambda: assign_uc

        resp = client.post("/admin-room/assign", json={"user_id": USER_ID, "role_slug": "super_admin"})

        assert resp.status_code == 200
        role_repo.get_by_slug.assert_awaited_once_with("super_admin")
        # The use case must receive a numeric role id, not the slug.
        assert assign_uc.await_args.args[0].role_id == 7

    def test_assign_accepts_numeric_role_id(self, client: TestClient) -> None:
        role_repo = MagicMock()
        role_repo.get_by_slug = AsyncMock()

        assign_uc = AsyncMock()
        assign_uc.return_value = Ok(MagicMock(was_assigned=True))

        app = client.app
        app.dependency_overrides[get_role_repo] = lambda: role_repo
        app.dependency_overrides[get_assign_role_use_case] = lambda: assign_uc

        resp = client.post("/admin-room/assign", json={"user_id": USER_ID, "role_slug": "7"})

        assert resp.status_code == 200
        role_repo.get_by_slug.assert_not_awaited()
        assert assign_uc.await_args.args[0].role_id == 7

    def test_assign_unknown_slug_is_404_not_500(self, client: TestClient) -> None:
        """An unknown slug must surface as 404 instead of an int() ValueError 500."""
        role_repo = MagicMock()
        role_repo.get_by_slug = AsyncMock(return_value=Err(AppError.NOT_FOUND))

        assign_uc = AsyncMock()
        assign_uc.return_value = Ok(MagicMock(was_assigned=True))

        app = client.app
        app.dependency_overrides[get_role_repo] = lambda: role_repo
        app.dependency_overrides[get_assign_role_use_case] = lambda: assign_uc

        resp = client.post("/admin-room/assign", json={"user_id": USER_ID, "role_slug": "no_such_role"})

        assert resp.status_code == 404
        assign_uc.assert_not_awaited()


class TestRevokeRole:
    def test_revoke_resolves_slug_to_role_id(self, client: TestClient) -> None:
        role_repo = MagicMock()
        role_repo.get_by_slug = AsyncMock(return_value=Ok(_role(role_id=7)))

        revoke_uc = AsyncMock()
        revoke_uc.return_value = Ok(MagicMock(was_revoked=True))

        app = client.app
        app.dependency_overrides[get_role_repo] = lambda: role_repo
        app.dependency_overrides[get_revoke_role_use_case] = lambda: revoke_uc

        resp = client.post("/admin-room/revoke", json={"user_id": USER_ID, "role_slug": "super_admin"})

        assert resp.status_code == 200
        assert revoke_uc.await_args.args[0].role_id == 7

    def test_revoke_unknown_slug_is_404_not_500(self, client: TestClient) -> None:
        role_repo = MagicMock()
        role_repo.get_by_slug = AsyncMock(return_value=Err(AppError.NOT_FOUND))

        revoke_uc = AsyncMock()
        revoke_uc.return_value = Ok(MagicMock(was_revoked=True))

        app = client.app
        app.dependency_overrides[get_role_repo] = lambda: role_repo
        app.dependency_overrides[get_revoke_role_use_case] = lambda: revoke_uc

        resp = client.post("/admin-room/revoke", json={"user_id": USER_ID, "role_slug": "no_such_role"})

        assert resp.status_code == 404
        revoke_uc.assert_not_awaited()


def _session_ctx(rows: list[SimpleNamespace], scalar: object = None) -> MagicMock:
    """Build a mock async session whose execute() returns ``rows``."""
    session = AsyncMock()
    result = MagicMock()
    result.all.return_value = rows
    result.scalar.return_value = scalar
    session.execute = AsyncMock(return_value=result)
    session.__aenter__ = AsyncMock(return_value=session)
    session.__aexit__ = AsyncMock(return_value=False)
    return session


class TestReadBackQueries:
    """Presence/permissions must aggregate ``user_accounts`` rows.

    Both endpoints are read-back surfaces for the roles tab (D1) and the online
    users tab. Reading the legacy ``users`` table silently returns an empty list
    because that table has no ``name``/``email`` columns after the auth
    migration, so the console can never show an assignment it just made.
    """

    def test_permissions_reads_user_accounts(self, client: TestClient) -> None:
        rows = [
            SimpleNamespace(
                user_id=USER_ID,
                name="E2E Admin",
                email=EMAIL,
                role_id=1,
                role_name="Super Admin",
                role_slug="super_admin",
                perm_slug="admin",
            )
        ]
        session = _session_ctx(rows)

        with patch.object(
            admin_user_mgmt_routes,
            "get_async_session_factory",
            MagicMock(return_value=MagicMock(return_value=session)),
        ):
            resp = client.get("/admin-room/permissions")

        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["user_id"] == USER_ID
        assert data[0]["email"] == EMAIL
        assert data[0]["roles"][0]["slug"] == "super_admin"
        assert data[0]["permissions"] == ["admin"]

        sql = str(session.execute.await_args_list[0].args[0])
        assert "FROM user_accounts" in sql
        assert "FROM users " not in sql
        # ``permissions`` is keyed by ``code``, not ``slug``.
        assert "p.code AS perm_slug" in sql

    def test_user_presence_reads_user_accounts(self, client: TestClient) -> None:
        rows = [
            SimpleNamespace(
                user_id=USER_ID,
                name="E2E Admin",
                email=EMAIL,
                session_id="sess-1",
                expires_at=None,
                revoked_at=None,
                seen_at=datetime(2026, 1, 1, 12, 0, tzinfo=UTC),
                ip_address="127.0.0.1",
            )
        ]
        session = _session_ctx(rows)

        app = client.app
        app.state.redis = None

        with patch.object(
            admin_user_mgmt_routes,
            "get_async_session_factory",
            MagicMock(return_value=MagicMock(return_value=session)),
        ):
            resp = client.get("/users/presence")

        assert resp.status_code == 200
        data = resp.json()
        assert data["total_users"] == 1
        assert data["online_users"] == 1
        assert data["users"][0]["email"] == EMAIL
        # The real ``last_seen`` comes from ``COALESCE(last_seen_at, issued_at)``.
        assert data["users"][0]["last_seen"] == "2026-01-01T12:00:00+00:00"

        sql = str(session.execute.await_args_list[0].args[0])
        assert "FROM user_accounts" in sql
        assert "FROM users " not in sql
        # ``user_sessions`` stores issued_at/revoked_at/last_seen_at.
        assert "s.created_at" not in sql
        assert "s.revoked IS NULL" not in sql
        assert "s.revoked_at IS NULL" in sql
