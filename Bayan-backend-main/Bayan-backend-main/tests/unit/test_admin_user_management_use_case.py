"""Unit tests for AdminUserManagementUseCase.

BAYAN — Phase 1-3: List, grant, and revoke admin (RBAC super_admin role).
"""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from application.admin.manage_admin_users_use_case import AdminUserManagementUseCase
from domain.entities.audit_event import AuditEvent
from domain.entities.role import Role
from domain.entities.user import User
from shared.errors import AppError
from shared.ids import RoleId, TenantId, UserId, mk_role_id, mk_tenant_id
from shared.result import Err, Ok
from tests.conftest import DEFAULT_TEST_TENANT


def _mock_role(*, role_id: RoleId = mk_role_id(1), slug: str = "super_admin") -> Role:
    return Role(
        tenant_id=mk_tenant_id("00000000000000000000000000000000"),
        id=role_id,
        name="Super Admin",
        slug=slug,
    )


def _mock_user(
    *,
    user_id: UserId = UserId("u1"),
    email: str = "admin@example.com",
    display_name: str = "Admin User",
    tenant_id: TenantId = DEFAULT_TEST_TENANT,
) -> User:
    return User(
        tenant_id=tenant_id,
        id=user_id,
        email=email,
        display_name=display_name,
        email_verified=True,
    )


@pytest.fixture
def mock_user_repo() -> MagicMock:
    repo = MagicMock()
    repo.get_by_id = AsyncMock()
    return repo


@pytest.fixture
def mock_role_repo() -> MagicMock:
    repo = MagicMock()
    repo.get_by_slug = AsyncMock()
    repo.get_user_role_slugs = AsyncMock(return_value=Ok(["super_admin"]))
    repo.get_users_by_role_slug = AsyncMock()
    repo.assign_role_to_user = AsyncMock(return_value=Ok(None))
    repo.revoke_role_from_user = AsyncMock(return_value=Ok(None))
    return repo


@pytest.fixture
def mock_audit_repo() -> MagicMock:
    repo = MagicMock()
    repo.log_event = AsyncMock(return_value=Ok(None))
    repo.get_recent_admin_grant_event = AsyncMock(return_value=Ok(None))
    return repo


@pytest.fixture
def uc(
    mock_user_repo: MagicMock,
    mock_role_repo: MagicMock,
    mock_audit_repo: MagicMock,
) -> AdminUserManagementUseCase:
    return AdminUserManagementUseCase(
        user_repo=mock_user_repo,
        role_repo=mock_role_repo,
        audit_repo=mock_audit_repo,
    )


# ── test helpers ────────────────────────────────────────────────────────────────


def _setup_role_mocks(mock_role_repo: MagicMock, role: Role | None = None) -> Role:
    if role is None:
        role = _mock_role()
    mock_role_repo.get_by_slug.return_value = Ok(role)
    return role


# ═══════════════════════════════════════════════════════════════════════════════
# PHASE 1 ── List admin users
# ═══════════════════════════════════════════════════════════════════════════════


class TestListAdminUsers:
    async def test_empty_list_when_no_admins(
        self,
        uc: AdminUserManagementUseCase,
        mock_role_repo: MagicMock,
        mock_user_repo: MagicMock,
        mock_audit_repo: MagicMock,
    ) -> None:
        _setup_role_mocks(mock_role_repo)
        mock_role_repo.get_users_by_role_slug.return_value = Ok([])

        result = await uc.list_admin_users()
        assert result.is_ok()
        items = result.unwrap()
        assert items == []

    async def test_returns_users_with_role(
        self,
        uc: AdminUserManagementUseCase,
        mock_role_repo: MagicMock,
        mock_user_repo: MagicMock,
        mock_audit_repo: MagicMock,
    ) -> None:
        _setup_role_mocks(mock_role_repo)
        user_a = _mock_user(user_id=UserId("u1"), email="a@x.com", display_name="Alice")
        user_b = _mock_user(user_id=UserId("u2"), email="b@y.com", display_name="Bob")
        mock_role_repo.get_users_by_role_slug.return_value = Ok([UserId("u1"), UserId("u2")])
        mock_user_repo.get_by_id = AsyncMock(side_effect=[Ok(user_a), Ok(user_b)])

        result = await uc.list_admin_users()
        assert result.is_ok()
        items = result.unwrap()
        assert len(items) == 2
        assert items[0].user_id == UserId("u1")
        assert items[0].email == "a@x.com"
        assert items[0].name == "Alice"
        assert items[1].user_id == UserId("u2")
        assert items[1].email == "b@y.com"
        assert items[1].name == "Bob"

    async def test_skips_users_that_no_longer_exist(
        self,
        uc: AdminUserManagementUseCase,
        mock_role_repo: MagicMock,
        mock_user_repo: MagicMock,
        mock_audit_repo: MagicMock,
    ) -> None:
        _setup_role_mocks(mock_role_repo)
        mock_role_repo.get_users_by_role_slug.return_value = Ok([UserId("u1"), UserId("u2")])
        mock_user_repo.get_by_id = AsyncMock(
            side_effect=[Err(AppError.NOT_FOUND), Ok(_mock_user(user_id=UserId("u2"), email="b@y.com"))]
        )

        result = await uc.list_admin_users()
        assert result.is_ok()
        items = result.unwrap()
        assert len(items) == 1
        assert items[0].user_id == UserId("u2")

    async def test_returns_nulls_for_grant_info_when_no_audit_events(
        self,
        uc: AdminUserManagementUseCase,
        mock_role_repo: MagicMock,
        mock_user_repo: MagicMock,
        mock_audit_repo: MagicMock,
    ) -> None:
        _setup_role_mocks(mock_role_repo)
        mock_role_repo.get_users_by_role_slug.return_value = Ok([UserId("u1")])
        mock_user_repo.get_by_id.return_value = Ok(_mock_user())
        mock_audit_repo.get_recent_admin_grant_event.return_value = Ok(None)

        result = await uc.list_admin_users()
        assert result.is_ok()
        items = result.unwrap()
        assert len(items) == 1
        assert items[0].granted_at is None
        assert items[0].granted_by is None
        assert items[0].granted_by_name is None

    async def test_uses_audit_event_for_grant_info(
        self,
        uc: AdminUserManagementUseCase,
        mock_role_repo: MagicMock,
        mock_user_repo: MagicMock,
        mock_audit_repo: MagicMock,
    ) -> None:
        _setup_role_mocks(mock_role_repo)
        mock_role_repo.get_users_by_role_slug.return_value = Ok([UserId("u1")])
        mock_user_repo.get_by_id = AsyncMock(
            side_effect=[
                Ok(_mock_user(user_id=UserId("u1"), email="admin@x.com")),
                Ok(_mock_user(user_id=UserId("granter"), display_name="Granter User")),
            ]
        )
        ts = datetime.now(tz=UTC)
        mock_audit_repo.get_recent_admin_grant_event.return_value = Ok(
            AuditEvent(
                tenant_id=DEFAULT_TEST_TENANT,
                id="evt-1",
                timestamp=ts,
                actor_id=UserId("granter"),
                action="ADMIN_GRANTED",
                metadata={"target_user_id": "u1"},
            )
        )

        result = await uc.list_admin_users()
        assert result.is_ok()
        items = result.unwrap()
        assert len(items) == 1
        assert items[0].granted_at == ts.isoformat()
        assert items[0].granted_by == UserId("granter")
        assert items[0].granted_by_name == "Granter User"

    async def test_role_not_found_returns_error(
        self,
        uc: AdminUserManagementUseCase,
        mock_role_repo: MagicMock,
    ) -> None:
        mock_role_repo.get_by_slug.return_value = Err(AppError.NOT_FOUND)

        result = await uc.list_admin_users()
        assert result.is_err()


# ═══════════════════════════════════════════════════════════════════════════════
# PHASE 2 ── Grant admin
# ═══════════════════════════════════════════════════════════════════════════════


class TestGrantAdmin:
    async def test_grant_success(
        self,
        uc: AdminUserManagementUseCase,
        mock_role_repo: MagicMock,
        mock_user_repo: MagicMock,
        mock_audit_repo: MagicMock,
    ) -> None:
        actor_id = UserId("actor")
        target_id = UserId("target")
        role = _setup_role_mocks(mock_role_repo, _mock_role(role_id=mk_role_id(2)))
        mock_user_repo.get_by_id.return_value = Ok(_mock_user(user_id=target_id))
        mock_role_repo.assign_role_to_user.return_value = Ok(None)
        mock_audit_repo.log_event.return_value = Ok(None)

        result = await uc.grant_admin(actor_id=actor_id, target_user_id=target_id)
        assert result.is_ok()
        output = result.unwrap()
        assert output.user_id == target_id

        mock_role_repo.assign_role_to_user.assert_awaited_once_with(target_id, role.id)
        mock_audit_repo.log_event.assert_awaited_once()

    async def test_grant_nonexistent_user_fails(
        self,
        uc: AdminUserManagementUseCase,
        mock_role_repo: MagicMock,
        mock_user_repo: MagicMock,
    ) -> None:
        _setup_role_mocks(mock_role_repo)
        mock_user_repo.get_by_id.return_value = Err(AppError.NOT_FOUND)

        result = await uc.grant_admin(actor_id=UserId("actor"), target_user_id=UserId("missing"))
        assert result.is_err()
        assert result.error is AppError.NOT_FOUND

    async def test_grant_role_not_found_fails(
        self,
        uc: AdminUserManagementUseCase,
        mock_role_repo: MagicMock,
        mock_user_repo: MagicMock,
    ) -> None:
        target_id = UserId("target")
        mock_user_repo.get_by_id.return_value = Ok(_mock_user(user_id=target_id))
        mock_role_repo.get_by_slug.return_value = Err(AppError.NOT_FOUND)

        result = await uc.grant_admin(actor_id=UserId("actor"), target_user_id=target_id)
        assert result.is_err()
        assert result.error is AppError.NOT_FOUND

    async def test_grant_idempotent(
        self,
        uc: AdminUserManagementUseCase,
        mock_role_repo: MagicMock,
        mock_user_repo: MagicMock,
        mock_audit_repo: MagicMock,
    ) -> None:
        actor_id = UserId("actor")
        target_id = UserId("target")
        _setup_role_mocks(mock_role_repo)
        mock_user_repo.get_by_id.return_value = Ok(_mock_user(user_id=target_id))
        mock_role_repo.assign_role_to_user.return_value = Ok(None)
        mock_audit_repo.log_event.return_value = Ok(None)

        result = await uc.grant_admin(actor_id=actor_id, target_user_id=target_id)
        assert result.is_ok()

        result2 = await uc.grant_admin(actor_id=actor_id, target_user_id=target_id)
        assert result2.is_ok()

    async def test_grant_forbidden_for_non_super_admin(
        self,
        uc: AdminUserManagementUseCase,
        mock_role_repo: MagicMock,
        mock_user_repo: MagicMock,
    ) -> None:
        """C-2: a plain `admin` actor must not be able to grant super_admin."""
        mock_role_repo.get_user_role_slugs.return_value = Ok(["admin"])

        result = await uc.grant_admin(
            actor_id=UserId("plain-admin"),
            target_user_id=UserId("plain-admin"),
        )

        assert result.is_err()
        assert result.error is AppError.FORBIDDEN
        # The escalation must be rejected before any role mutation.
        mock_role_repo.assign_role_to_user.assert_not_awaited()
        mock_user_repo.get_by_id.assert_not_awaited()

    async def test_grant_forbidden_when_actor_has_no_roles(
        self,
        uc: AdminUserManagementUseCase,
        mock_role_repo: MagicMock,
    ) -> None:
        mock_role_repo.get_user_role_slugs.return_value = Ok([])

        result = await uc.grant_admin(
            actor_id=UserId("nobody"),
            target_user_id=UserId("nobody"),
        )

        assert result.is_err()
        assert result.error is AppError.FORBIDDEN

    async def test_grant_role_lookup_failure_propagates(
        self,
        uc: AdminUserManagementUseCase,
        mock_role_repo: MagicMock,
    ) -> None:
        mock_role_repo.get_user_role_slugs.return_value = Err(AppError.UNAVAILABLE)

        result = await uc.grant_admin(
            actor_id=UserId("actor"),
            target_user_id=UserId("target"),
        )

        assert result.is_err()
        assert result.error is AppError.UNAVAILABLE


# ═══════════════════════════════════════════════════════════════════════════════
# PHASE 3 ── Revoke admin
# ═══════════════════════════════════════════════════════════════════════════════


class TestRevokeAdmin:
    async def test_revoke_success(
        self,
        uc: AdminUserManagementUseCase,
        mock_role_repo: MagicMock,
        mock_audit_repo: MagicMock,
    ) -> None:
        actor_id = UserId("actor")
        target_id = UserId("target")
        role = _setup_role_mocks(mock_role_repo, _mock_role(role_id=mk_role_id(3)))
        mock_role_repo.revoke_role_from_user.return_value = Ok(None)
        mock_audit_repo.log_event.return_value = Ok(None)

        result = await uc.revoke_admin(actor_id=actor_id, target_user_id=target_id)
        assert result.is_ok()
        output = result.unwrap()
        assert output.user_id == target_id
        assert output.was_revoked is True

        mock_role_repo.revoke_role_from_user.assert_awaited_once_with(target_id, role.id)
        mock_audit_repo.log_event.assert_awaited_once()

    async def test_revoke_role_not_found_fails(
        self,
        uc: AdminUserManagementUseCase,
        mock_role_repo: MagicMock,
    ) -> None:
        mock_role_repo.get_by_slug.return_value = Err(AppError.NOT_FOUND)

        result = await uc.revoke_admin(actor_id=UserId("actor"), target_user_id=UserId("target"))
        assert result.is_err()
        assert result.error is AppError.NOT_FOUND

    async def test_revoke_idempotent(
        self,
        uc: AdminUserManagementUseCase,
        mock_role_repo: MagicMock,
        mock_audit_repo: MagicMock,
    ) -> None:
        actor_id = UserId("actor")
        target_id = UserId("target")
        _setup_role_mocks(mock_role_repo)
        mock_role_repo.revoke_role_from_user.return_value = Ok(None)
        mock_audit_repo.log_event.return_value = Ok(None)

        result = await uc.revoke_admin(actor_id=actor_id, target_user_id=target_id)
        assert result.is_ok()

        result2 = await uc.revoke_admin(actor_id=actor_id, target_user_id=target_id)
        assert result2.is_ok()

    async def test_revoke_forbidden_for_non_super_admin(
        self,
        uc: AdminUserManagementUseCase,
        mock_role_repo: MagicMock,
    ) -> None:
        """C-2: a plain `admin` actor must not be able to revoke super_admin."""
        mock_role_repo.get_user_role_slugs.return_value = Ok(["admin"])

        result = await uc.revoke_admin(
            actor_id=UserId("plain-admin"),
            target_user_id=UserId("real-super-admin"),
        )

        assert result.is_err()
        assert result.error is AppError.FORBIDDEN
        mock_role_repo.revoke_role_from_user.assert_not_awaited()
