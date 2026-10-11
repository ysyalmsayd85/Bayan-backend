"""Tests for application/admin/manage_users_use_case.py."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from application.admin.manage_users_use_case import ManageUsersUseCase
from domain.entities.admin import Admin, AdminRole
from domain.entities.user import User
from domain.value_objects.user_status import UserStatus
from shared.ids import UserId
from shared.result import Err, Ok


@pytest.fixture
def user_repo() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def admin_repo() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def audit_repo() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def use_case(user_repo: AsyncMock, admin_repo: AsyncMock, audit_repo: AsyncMock) -> ManageUsersUseCase:
    return ManageUsersUseCase(user_repo, admin_repo, audit_repo)


def _active_admin(user_id: str = "admin1") -> Admin:
    return Admin(
        tenant_id="t1",
        user_id=UserId(user_id),
        role=AdminRole.SUB_ADMIN,
        permissions=frozenset(),
        added_by=UserId("super"),
        is_active=True,
    )


def _super_admin(user_id: str = "super1") -> Admin:
    return Admin(
        tenant_id="t1",
        user_id=UserId(user_id),
        role=AdminRole.SUPER_ADMIN,
        permissions=frozenset(),
        added_by=UserId("root"),
        is_active=True,
    )


def _user(user_id: str = "u1") -> User:
    return User(
        tenant_id="t1",
        id=UserId(user_id),
        display_name="user1",
    )


class TestBanUser:
    async def test_ban_success(
        self, use_case: ManageUsersUseCase, user_repo: AsyncMock, admin_repo: AsyncMock, audit_repo: AsyncMock
    ) -> None:
        admin_repo.get_by_id.return_value = Ok(_active_admin())
        user_repo.get_by_id.return_value = Ok(_user())
        user_repo.save.return_value = Ok(None)
        audit_repo.log_event.return_value = Ok(None)

        result = await use_case.ban_user(actor_id=UserId("admin1"), target_user_id=UserId("u1"))
        assert result.is_ok()
        assert result.unwrap().is_banned is True

    async def test_ban_self_rejected(self, use_case: ManageUsersUseCase, admin_repo: AsyncMock) -> None:
        admin_repo.get_by_id.return_value = Ok(_active_admin())
        result = await use_case.ban_user(actor_id=UserId("admin1"), target_user_id=UserId("admin1"))
        assert result.is_err()

    async def test_ban_not_admin(self, use_case: ManageUsersUseCase, admin_repo: AsyncMock) -> None:
        admin_repo.get_by_id.return_value = Err(...)
        result = await use_case.ban_user(actor_id=UserId("nonadmin"), target_user_id=UserId("u1"))
        assert result.is_err()

    async def test_ban_inactive_admin(self, use_case: ManageUsersUseCase, admin_repo: AsyncMock) -> None:
        inactive = Admin(
            tenant_id="t1",
            user_id=UserId("admin1"),
            role=AdminRole.SUB_ADMIN,
            permissions=frozenset(),
            added_by=UserId("super"),
            is_active=False,
        )
        admin_repo.get_by_id.return_value = Ok(inactive)
        result = await use_case.ban_user(actor_id=UserId("admin1"), target_user_id=UserId("u1"))
        assert result.is_err()

    async def test_ban_user_not_found(
        self, use_case: ManageUsersUseCase, admin_repo: AsyncMock, user_repo: AsyncMock
    ) -> None:
        admin_repo.get_by_id.return_value = Ok(_active_admin())
        user_repo.get_by_id.return_value = Err(...)
        result = await use_case.ban_user(actor_id=UserId("admin1"), target_user_id=UserId("nonexistent"))
        assert result.is_err()

    async def test_ban_save_failure(
        self, use_case: ManageUsersUseCase, admin_repo: AsyncMock, user_repo: AsyncMock
    ) -> None:
        admin_repo.get_by_id.return_value = Ok(_active_admin())
        user_repo.get_by_id.return_value = Ok(_user())
        user_repo.save.return_value = Err(...)
        result = await use_case.ban_user(actor_id=UserId("admin1"), target_user_id=UserId("u1"))
        assert result.is_err()


class TestUnbanUser:
    async def test_unban_success(
        self, use_case: ManageUsersUseCase, user_repo: AsyncMock, admin_repo: AsyncMock, audit_repo: AsyncMock
    ) -> None:
        admin_repo.get_by_id.return_value = Ok(_active_admin())
        user_repo.get_by_id.return_value = Ok(_user())
        user_repo.save.return_value = Ok(None)
        audit_repo.log_event.return_value = Ok(None)

        result = await use_case.unban_user(actor_id=UserId("admin1"), target_user_id=UserId("u1"))
        assert result.is_ok()
        assert result.unwrap().is_banned is False

    async def test_unban_self_rejected(self, use_case: ManageUsersUseCase, admin_repo: AsyncMock) -> None:
        admin_repo.get_by_id.return_value = Ok(_active_admin())
        result = await use_case.unban_user(actor_id=UserId("admin1"), target_user_id=UserId("admin1"))
        assert result.is_err()


class TestGrantAdmin:
    async def test_grant_success(
        self, use_case: ManageUsersUseCase, user_repo: AsyncMock, admin_repo: AsyncMock, audit_repo: AsyncMock
    ) -> None:
        admin_repo.get_by_id.side_effect = [Ok(_super_admin()), Err(...)]
        user_repo.get_by_id.return_value = Ok(_user())
        admin_repo.save.return_value = Ok(None)
        audit_repo.log_event.return_value = Ok(None)

        result = await use_case.grant_admin(actor_id=UserId("super1"), target_user_id=UserId("u1"))
        assert result.is_ok()
        assert result.unwrap().role == AdminRole.SUB_ADMIN

    async def test_grant_not_super_admin(self, use_case: ManageUsersUseCase, admin_repo: AsyncMock) -> None:
        admin_repo.get_by_id.return_value = Ok(_active_admin("regular_admin"))
        result = await use_case.grant_admin(actor_id=UserId("regular_admin"), target_user_id=UserId("u1"))
        assert result.is_err()

    async def test_grant_already_admin(
        self, use_case: ManageUsersUseCase, user_repo: AsyncMock, admin_repo: AsyncMock
    ) -> None:
        admin_repo.get_by_id.side_effect = [Ok(_super_admin()), Ok(_active_admin("u1"))]
        user_repo.get_by_id.return_value = Ok(_user())
        result = await use_case.grant_admin(actor_id=UserId("super1"), target_user_id=UserId("u1"))
        assert result.is_err()

    async def test_grant_user_not_found(
        self, use_case: ManageUsersUseCase, admin_repo: AsyncMock, user_repo: AsyncMock
    ) -> None:
        admin_repo.get_by_id.return_value = Ok(_super_admin())
        user_repo.get_by_id.return_value = Err(...)
        result = await use_case.grant_admin(actor_id=UserId("super1"), target_user_id=UserId("nonexistent"))
        assert result.is_err()


class TestRevokeAdmin:
    async def test_revoke_success(
        self, use_case: ManageUsersUseCase, admin_repo: AsyncMock, audit_repo: AsyncMock
    ) -> None:
        target = _active_admin("target1")
        admin_repo.get_by_id.side_effect = [Ok(_super_admin()), Ok(target)]
        admin_repo.save.return_value = Ok(None)
        audit_repo.log_event.return_value = Ok(None)

        result = await use_case.revoke_admin(actor_id=UserId("super1"), target_admin_id=UserId("target1"))
        assert result.is_ok()

    async def test_revoke_self_rejected(self, use_case: ManageUsersUseCase, admin_repo: AsyncMock) -> None:
        admin_repo.get_by_id.return_value = Ok(_super_admin())
        result = await use_case.revoke_admin(actor_id=UserId("super1"), target_admin_id=UserId("super1"))
        assert result.is_err()

    async def test_revoke_not_super_admin(self, use_case: ManageUsersUseCase, admin_repo: AsyncMock) -> None:
        admin_repo.get_by_id.return_value = Ok(_active_admin("reg"))
        result = await use_case.revoke_admin(actor_id=UserId("reg"), target_admin_id=UserId("target1"))
        assert result.is_err()

    async def test_revoke_target_not_found(self, use_case: ManageUsersUseCase, admin_repo: AsyncMock) -> None:
        admin_repo.get_by_id.side_effect = [Ok(_super_admin()), Err(...)]
        result = await use_case.revoke_admin(actor_id=UserId("super1"), target_admin_id=UserId("nonexistent"))
        assert result.is_err()

    async def test_revoke_already_inactive(self, use_case: ManageUsersUseCase, admin_repo: AsyncMock) -> None:
        inactive = Admin(
            tenant_id="t1",
            user_id=UserId("target1"),
            role=AdminRole.SUB_ADMIN,
            permissions=frozenset(),
            added_by=UserId("super"),
            is_active=False,
        )
        admin_repo.get_by_id.side_effect = [Ok(_super_admin()), Ok(inactive)]
        result = await use_case.revoke_admin(actor_id=UserId("super1"), target_admin_id=UserId("target1"))
        assert result.is_err()
