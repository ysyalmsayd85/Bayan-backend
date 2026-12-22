"""Tests for presentation/api/routers/admin_router.py — Admin endpoints."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.admin.get_system_stats_use_case import GetSystemStatsUseCase
from application.admin.manage_admin_users_use_case import AdminUserManagementUseCase
from application.dto.system_stats_dto import SystemStatsDTO
from application.ports.repositories.admin_repo import AdminRepo
from application.ports.repositories.audit_repo import AuditRepo
from application.ports.repositories.book_request_repo import BookRequestRepo
from application.ports.repositories.role_repo import RoleRepo
from application.ports.repositories.user_repo import UserRepo
from application.use_cases.auth.assign_role_use_case import AssignRoleUseCase
from application.use_cases.auth.revoke_role_use_case import RevokeRoleUseCase
from domain.entities.user import User
from domain.value_objects.user_status import UserStatus
from presentation.api.auth import override_admin_permissions, require_admin_any
from presentation.api.dependencies import get_container
from presentation.api.routers.admin_router import router
from shared.errors import AppError
from shared.ids import BookId, RoleId, TenantId, UserId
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


class _FakeContainer:
    def __init__(self, **mocks: object) -> None:
        self._mocks: dict[type, object] = {}

    def register(self, cls: type, instance: object) -> None:
        self._mocks[cls] = instance

    def resolve(self, cls: type) -> object:
        try:
            return self._mocks[cls]
        except KeyError:
            raise KeyError(cls)


@pytest.fixture
def mock_stats_uc() -> AsyncMock:
    return AsyncMock(spec=GetSystemStatsUseCase)


@pytest.fixture
def mock_audit_repo() -> AsyncMock:
    return AsyncMock(spec=AuditRepo)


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
def mock_book_request_repo() -> AsyncMock:
    return AsyncMock(spec=BookRequestRepo)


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
def app(
    mock_stats_uc: AsyncMock,
    mock_audit_repo: AsyncMock,
    mock_user_repo: AsyncMock,
    mock_admin_repo: AsyncMock,
    mock_role_repo: AsyncMock,
    mock_book_request_repo: AsyncMock,
    mock_assign_role_uc: AsyncMock,
    mock_revoke_role_uc: AsyncMock,
    mock_admin_mgmt_uc: AsyncMock,
) -> FastAPI:
    app = FastAPI()
    app.include_router(router)

    container = _FakeContainer()
    container.register(GetSystemStatsUseCase, mock_stats_uc)
    container.register(AuditRepo, mock_audit_repo)
    container.register(UserRepo, mock_user_repo)
    container.register(AdminRepo, mock_admin_repo)
    container.register(RoleRepo, mock_role_repo)
    container.register(BookRequestRepo, mock_book_request_repo)
    container.register(AssignRoleUseCase, mock_assign_role_uc)
    container.register(RevokeRoleUseCase, mock_revoke_role_uc)
    container.register(AdminUserManagementUseCase, mock_admin_mgmt_uc)
    app.dependency_overrides[get_container] = lambda: container

    async def _bypass_admin() -> None:
        return None

    app.dependency_overrides[require_admin_any] = _bypass_admin
    override_admin_permissions(app, _bypass_admin)
    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


class TestSystemStats:
    def test_stats_ok(self, client: TestClient, mock_stats_uc: AsyncMock) -> None:
        dto = SystemStatsDTO(
            total_users=100,
            total_books=500,
        )
        mock_stats_uc.return_value = Ok(dto)

        resp = client.get("/admin/stats")

        assert resp.status_code == 200
        data = resp.json()
        assert data["total_users"] == 100
        assert data["total_books"] == 500

    def test_stats_error(self, client: TestClient, mock_stats_uc: AsyncMock) -> None:
        mock_stats_uc.return_value = Err(AppError.INTERNAL)

        resp = client.get("/admin/stats")
        assert resp.status_code in (400, 500, 503)


class TestAuditLog:
    def test_audit_log_ok(self, client: TestClient, mock_audit_repo: AsyncMock) -> None:
        mock_audit_repo.get_recent_events = AsyncMock(return_value=Ok([]))

        resp = client.get("/admin/audit-log")
        assert resp.status_code == 200
        data = resp.json()
        assert "events" in data
        assert data["total"] == 0

    def test_audit_log_error(self, client: TestClient, mock_audit_repo: AsyncMock) -> None:
        mock_audit_repo.get_recent_events = AsyncMock(return_value=Err(AppError.INTERNAL))

        resp = client.get("/admin/audit-log")
        assert resp.status_code in (400, 500, 503)


class TestListUsers:
    def test_list_users_ok(self, client: TestClient, mock_user_repo: AsyncMock, mock_admin_repo: AsyncMock) -> None:
        user = _make_user("u1")
        mock_user_repo.list_users = AsyncMock(return_value=Ok(([user], 1)))
        mock_admin_repo.get_all_active = AsyncMock(return_value=Ok([]))

        resp = client.get("/admin/users")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 1
        assert len(data["users"]) == 1

    def test_list_users_error(self, client: TestClient, mock_user_repo: AsyncMock) -> None:
        mock_user_repo.list_users = AsyncMock(return_value=Err(AppError.INTERNAL))

        resp = client.get("/admin/users")
        assert resp.status_code in (400, 500, 503)


class TestListAdminUsers:
    def test_list_admin_users_ok(self, client: TestClient, mock_admin_mgmt_uc: AsyncMock) -> None:
        mock_admin_mgmt_uc.list_admin_users = AsyncMock(return_value=Ok([]))

        resp = client.get("/admin/admin-users")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 0
        assert data["users"] == []


class TestListRequests:
    def test_list_requests_ok(self, client: TestClient, mock_book_request_repo: AsyncMock) -> None:
        mock_book_request_repo.list_all = AsyncMock(return_value=Ok(([], 0)))

        resp = client.get("/admin/requests")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 0
