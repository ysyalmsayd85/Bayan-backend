"""Tests for admin_router.py — toggle-status, toggle-admin, grant, revoke endpoints."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.admin.manage_admin_users_use_case import AdminUserManagementUseCase
from application.ports.repositories.admin_repo import AdminRepo
from application.ports.repositories.book_request_repo import BookRequestRepo
from application.ports.repositories.role_repo import RoleRepo
from application.ports.repositories.user_repo import UserRepo
from application.use_cases.auth.assign_role_use_case import AssignRoleUseCase
from application.use_cases.auth.revoke_role_use_case import RevokeRoleUseCase
from domain.entities.admin import Admin
from domain.entities.user import User
from domain.value_objects.user_status import UserStatus
from presentation.api.auth import override_admin_permissions, require_admin_any
from presentation.api.auth_deps import get_current_user
from presentation.api.dependencies import get_container
from presentation.api.routers.admin_router import router
from shared.errors import AppError
from shared.ids import RoleId, TenantId, UserId
from shared.result import Err, Ok

TEST_TENANT = TenantId("test-tenant")
ADMIN_USER_ID = UserId("admin-user-id")


def _make_user(user_id: str, status: UserStatus = UserStatus.ACTIVE) -> User:
    return User(
        tenant_id=TEST_TENANT,
        id=UserId(user_id),
        display_name="testuser",
        email="test@example.com",
        status=status,
        created_at=datetime(2025, 1, 1, tzinfo=UTC),
    )


def _make_admin_user(user_id: str, is_active: bool = True) -> Admin:
    return Admin(
        tenant_id=TEST_TENANT,
        user_id=UserId(user_id),
        is_active=is_active,
    )


class _FakeContainer:
    """Minimal container that resolves types to mocks via spec class matching."""

    def __init__(self, *mocks: object) -> None:
        self._mocks: dict[type, object] = {}
        for m in mocks:
            if hasattr(m, "_spec_class") and m._spec_class is not None:
                self._mocks[m._spec_class] = m
            elif hasattr(m, "_mock_methods") and hasattr(m, "_spec_class"):
                pass
            else:
                self._mocks[type(m)] = m

    def resolve(self, cls: type) -> object:
        if cls in self._mocks:
            return self._mocks[cls]
        raise KeyError(cls)


@pytest.fixture
def mock_user_repo() -> AsyncMock:
    return AsyncMock(spec=UserRepo)


@pytest.fixture
def mock_admin_repo() -> AsyncMock:
    return AsyncMock(spec=AdminRepo)


@pytest.fixture
def mock_role_repo() -> AsyncMock:
    return AsyncMock(spec=RoleRepo)


@pytest.fixture
def mock_assign_role_uc() -> AsyncMock:
    return AsyncMock(spec=AssignRoleUseCase)


@pytest.fixture
def mock_revoke_role_uc() -> AsyncMock:
    return AsyncMock(spec=RevokeRoleUseCase)


@pytest.fixture
def mock_admin_mgmt_uc() -> AsyncMock:
    return AsyncMock(spec=AdminUserManagementUseCase)


@pytest.fixture
def mock_book_request_repo() -> AsyncMock:
    return AsyncMock(spec=BookRequestRepo)


@pytest.fixture
def app(
    mock_user_repo: AsyncMock,
    mock_admin_repo: AsyncMock,
    mock_role_repo: AsyncMock,
    mock_assign_role_uc: AsyncMock,
    mock_revoke_role_uc: AsyncMock,
    mock_admin_mgmt_uc: AsyncMock,
    mock_book_request_repo: AsyncMock,
) -> FastAPI:
    app = FastAPI()
    app.include_router(router)

    container = _FakeContainer(
        mock_user_repo,
        mock_admin_repo,
        mock_role_repo,
        mock_assign_role_uc,
        mock_revoke_role_uc,
        mock_admin_mgmt_uc,
        mock_book_request_repo,
    )
    app.dependency_overrides[get_container] = lambda: container

    async def _bypass_admin() -> None:
        return None

    async def _bypass_current_user() -> UserId:
        return ADMIN_USER_ID

    app.dependency_overrides[require_admin_any] = _bypass_admin
    override_admin_permissions(app, _bypass_admin)
    app.dependency_overrides[get_current_user] = _bypass_current_user
    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


class TestToggleUserStatus:
    @patch("presentation.api.routers.admin_router.check_auth_rate_limit", new_callable=AsyncMock)
    def test_toggle_bans_active_user(
        self, _mock_rate: AsyncMock, client: TestClient, mock_user_repo: AsyncMock
    ) -> None:
        user = _make_user("u1", status=UserStatus.ACTIVE)
        mock_user_repo.get_by_id = AsyncMock(return_value=Ok(user))
        mock_user_repo.save = AsyncMock(return_value=Ok(user))

        resp = client.post("/admin/users/u1/toggle-status")

        assert resp.status_code == 200
        data = resp.json()
        assert data["user_id"] == "u1"
        assert data["status"] == "banned"

    @patch("presentation.api.routers.admin_router.check_auth_rate_limit", new_callable=AsyncMock)
    def test_toggle_unbans_banned_user(
        self, _mock_rate: AsyncMock, client: TestClient, mock_user_repo: AsyncMock
    ) -> None:
        user = _make_user("u1", status=UserStatus.BANNED)
        mock_user_repo.get_by_id = AsyncMock(return_value=Ok(user))
        mock_user_repo.save = AsyncMock(return_value=Ok(user))

        resp = client.post("/admin/users/u1/toggle-status")

        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "unbanned"

    @patch("presentation.api.routers.admin_router.check_auth_rate_limit", new_callable=AsyncMock)
    def test_toggle_user_not_found(self, _mock_rate: AsyncMock, client: TestClient, mock_user_repo: AsyncMock) -> None:
        mock_user_repo.get_by_id = AsyncMock(return_value=Err(AppError.NOT_FOUND))

        resp = client.post("/admin/users/999/toggle-status")

        assert resp.status_code == 404

    @patch("presentation.api.routers.admin_router.check_auth_rate_limit", new_callable=AsyncMock)
    def test_toggle_save_fails(self, _mock_rate: AsyncMock, client: TestClient, mock_user_repo: AsyncMock) -> None:
        user = _make_user("u1", status=UserStatus.ACTIVE)
        mock_user_repo.get_by_id = AsyncMock(return_value=Ok(user))
        mock_user_repo.save = AsyncMock(return_value=Err(AppError.INTERNAL))

        resp = client.post("/admin/users/u1/toggle-status")

        assert resp.status_code == 500


class TestToggleUserAdmin:
    @patch("presentation.api.routers.admin_router.check_auth_rate_limit", new_callable=AsyncMock)
    def test_grants_admin_to_non_admin(
        self,
        _mock_rate: AsyncMock,
        client: TestClient,
        mock_admin_repo: AsyncMock,
        mock_role_repo: AsyncMock,
        mock_assign_role_uc: AsyncMock,
    ) -> None:
        mock_admin_repo.get_by_id = AsyncMock(return_value=Err(AppError.NOT_FOUND))
        role = MagicMock()
        role.id = RoleId(1)
        mock_role_repo.get_user_role_slugs = AsyncMock(return_value=Ok(["super_admin"]))
        mock_role_repo.get_by_slug = AsyncMock(return_value=Ok(role))
        mock_assign_role_uc.return_value = Ok(None)

        resp = client.post("/admin/users/u1/toggle-admin")

        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "granted"

    @patch("presentation.api.routers.admin_router.check_auth_rate_limit", new_callable=AsyncMock)
    def test_revokes_admin_from_admin(
        self,
        _mock_rate: AsyncMock,
        client: TestClient,
        mock_admin_repo: AsyncMock,
        mock_role_repo: AsyncMock,
        mock_revoke_role_uc: AsyncMock,
    ) -> None:
        admin = _make_admin_user("u1", is_active=True)
        mock_admin_repo.get_by_id = AsyncMock(return_value=Ok(admin))
        role = MagicMock()
        role.id = RoleId(1)
        mock_role_repo.get_user_role_slugs = AsyncMock(return_value=Ok(["super_admin"]))
        mock_role_repo.get_by_slug = AsyncMock(return_value=Ok(role))
        mock_revoke_role_uc.return_value = Ok(None)

        resp = client.post("/admin/users/u1/toggle-admin")

        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "revoked"

    @patch("presentation.api.routers.admin_router.check_auth_rate_limit", new_callable=AsyncMock)
    def test_role_not_found(
        self, _mock_rate: AsyncMock, client: TestClient, mock_admin_repo: AsyncMock, mock_role_repo: AsyncMock
    ) -> None:
        mock_admin_repo.get_by_id = AsyncMock(return_value=Err(AppError.NOT_FOUND))
        mock_role_repo.get_user_role_slugs = AsyncMock(return_value=Ok(["super_admin"]))
        mock_role_repo.get_by_slug = AsyncMock(return_value=Err(AppError.NOT_FOUND))

        resp = client.post("/admin/users/u1/toggle-admin")

        assert resp.status_code == 404

    @patch("presentation.api.routers.admin_router.check_auth_rate_limit", new_callable=AsyncMock)
    def test_toggle_admin_forbidden_for_non_super_admin(
        self, _mock_rate: AsyncMock, client: TestClient, mock_admin_repo: AsyncMock, mock_role_repo: AsyncMock
    ) -> None:
        """C-2: a plain `admin` actor gets 403 when toggling admin status."""
        mock_admin_repo.get_by_id = AsyncMock(return_value=Err(AppError.NOT_FOUND))
        mock_role_repo.get_user_role_slugs = AsyncMock(return_value=Ok(["admin"]))

        resp = client.post("/admin/users/u1/toggle-admin")

        assert resp.status_code == 403


class TestGrantAdminUser:
    def test_grant_ok(self, client: TestClient, mock_admin_mgmt_uc: AsyncMock) -> None:
        mock_admin_mgmt_uc.grant_admin = AsyncMock(return_value=Ok(None))

        resp = client.post("/admin/admin-users/grant", json={"user_id": "u1"})

        assert resp.status_code == 200
        data = resp.json()
        assert data["user_id"] == "u1"
        assert data["status"] == "granted"

    def test_grant_error(self, client: TestClient, mock_admin_mgmt_uc: AsyncMock) -> None:
        mock_admin_mgmt_uc.grant_admin = AsyncMock(return_value=Err(AppError.INTERNAL))

        resp = client.post("/admin/admin-users/grant", json={"user_id": "u1"})

        assert resp.status_code in (400, 500)


class TestRevokeAdminUser:
    def test_revoke_ok(self, client: TestClient, mock_admin_mgmt_uc: AsyncMock) -> None:
        mock_admin_mgmt_uc.revoke_admin = AsyncMock(return_value=Ok(None))

        resp = client.post("/admin/admin-users/revoke", json={"user_id": "u1"})

        assert resp.status_code == 200
        data = resp.json()
        assert data["user_id"] == "u1"
        assert data["status"] == "revoked"

    def test_revoke_error(self, client: TestClient, mock_admin_mgmt_uc: AsyncMock) -> None:
        mock_admin_mgmt_uc.revoke_admin = AsyncMock(return_value=Err(AppError.INTERNAL))

        resp = client.post("/admin/admin-users/revoke", json={"user_id": "u1"})

        assert resp.status_code in (400, 500)
