"""Unit tests for infrastructure/web_admin_seeder.py.

BAYAN — Phase 1: Self-healing web super-admin bootstrap.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from domain.entities.role import Role
from domain.entities.user import User
from infrastructure.web_admin_seeder import ensure_super_admin_emails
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
    email_verified: bool = True,
    tenant_id: TenantId = DEFAULT_TEST_TENANT,
) -> User:
    return User(
        tenant_id=tenant_id,
        id=user_id,
        email=email,
        email_verified=email_verified,
    )


@pytest.fixture
def mock_user_repo() -> MagicMock:
    repo = MagicMock()
    repo.get_by_email = AsyncMock()
    return repo


@pytest.fixture
def mock_role_repo() -> MagicMock:
    repo = MagicMock()
    repo.get_by_slug = AsyncMock()
    repo.get_user_role_slugs = AsyncMock()
    repo.assign_role_to_user = AsyncMock(return_value=Ok(None))
    repo.seed_role_permissions = AsyncMock(return_value=Ok(None))
    return repo


class TestEnsureSuperAdminEmails:
    """Tests for the ensure_super_admin_emails function."""

    async def test_empty_list_is_noop(
        self,
        mock_user_repo: MagicMock,
        mock_role_repo: MagicMock,
    ) -> None:
        await ensure_super_admin_emails(mock_user_repo, mock_role_repo, [])
        mock_user_repo.get_by_email.assert_not_called()
        mock_role_repo.get_by_slug.assert_not_called()

    async def test_no_account_found_skips(
        self,
        mock_user_repo: MagicMock,
        mock_role_repo: MagicMock,
    ) -> None:
        mock_role_repo.get_by_slug.return_value = Ok(_mock_role())
        mock_user_repo.get_by_email.return_value = Err(AppError.NOT_FOUND)

        await ensure_super_admin_emails(
            mock_user_repo,
            mock_role_repo,
            ["missing@example.com"],
        )

        mock_user_repo.get_by_email.assert_awaited_once_with("missing@example.com")
        mock_role_repo.assign_role_to_user.assert_not_called()

    async def test_unverified_account_skips(
        self,
        mock_user_repo: MagicMock,
        mock_role_repo: MagicMock,
    ) -> None:
        mock_role_repo.get_by_slug.return_value = Ok(_mock_role())
        user = _mock_user(email_verified=False)
        mock_user_repo.get_by_email.return_value = Ok(user)

        await ensure_super_admin_emails(
            mock_user_repo,
            mock_role_repo,
            ["unverified@example.com"],
        )

        mock_role_repo.assign_role_to_user.assert_not_called()

    async def test_already_admin_is_noop(
        self,
        mock_user_repo: MagicMock,
        mock_role_repo: MagicMock,
    ) -> None:
        mock_role_repo.get_by_slug.return_value = Ok(_mock_role())
        user = _mock_user()
        mock_user_repo.get_by_email.return_value = Ok(user)
        mock_role_repo.get_user_role_slugs.return_value = Ok(["super_admin"])

        await ensure_super_admin_emails(
            mock_user_repo,
            mock_role_repo,
            ["admin@example.com"],
        )

        mock_role_repo.assign_role_to_user.assert_not_called()

    async def test_fresh_elevation_assigns_role(
        self,
        mock_user_repo: MagicMock,
        mock_role_repo: MagicMock,
    ) -> None:
        role = _mock_role(role_id=mk_role_id(1))
        mock_role_repo.get_by_slug.return_value = Ok(role)
        user = _mock_user()
        mock_user_repo.get_by_email.return_value = Ok(user)
        mock_role_repo.get_user_role_slugs.return_value = Ok(["user"])

        await ensure_super_admin_emails(
            mock_user_repo,
            mock_role_repo,
            ["admin@example.com"],
        )

        mock_role_repo.assign_role_to_user.assert_awaited_once_with(
            user.id,
            role.id,
        )

    async def test_repo_lookup_failure_logged(
        self,
        mock_user_repo: MagicMock,
        mock_role_repo: MagicMock,
    ) -> None:
        mock_role_repo.get_by_slug.return_value = Ok(_mock_role())
        mock_user_repo.get_by_email.return_value = Err(AppError.UNAVAILABLE)

        await ensure_super_admin_emails(
            mock_user_repo,
            mock_role_repo,
            ["fail@example.com"],
        )

        mock_role_repo.assign_role_to_user.assert_not_called()

    async def test_role_lookup_failure_skips_all(
        self,
        mock_user_repo: MagicMock,
        mock_role_repo: MagicMock,
    ) -> None:
        mock_role_repo.get_by_slug.return_value = Err(AppError.UNAVAILABLE)

        await ensure_super_admin_emails(
            mock_user_repo,
            mock_role_repo,
            ["a@x.com", "b@y.com"],
        )

        mock_user_repo.get_by_email.assert_not_called()
        mock_role_repo.assign_role_to_user.assert_not_called()

    async def test_multiple_emails_all_elevated(
        self,
        mock_user_repo: MagicMock,
        mock_role_repo: MagicMock,
    ) -> None:
        role = _mock_role(role_id=mk_role_id(1))
        mock_role_repo.get_by_slug.return_value = Ok(role)
        user_a = _mock_user(user_id=UserId("u1"), email="a@x.com")
        user_b = _mock_user(user_id=UserId("u2"), email="b@y.com")
        mock_user_repo.get_by_email = AsyncMock(side_effect=[Ok(user_a), Ok(user_b)])
        mock_role_repo.get_user_role_slugs.return_value = Ok(["user"])

        await ensure_super_admin_emails(
            mock_user_repo,
            mock_role_repo,
            ["a@x.com", "b@y.com"],
        )

        assert mock_role_repo.assign_role_to_user.await_count == 2
