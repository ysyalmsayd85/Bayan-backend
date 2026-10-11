"""Tests for RegisterUserUseCase — S5 email verification + 1.1 password."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from application.use_cases.auth.register_user_uc import (
    RegisterUserInput,
    RegisterUserOutput,
    RegisterUserUseCase,
)
from domain.entities.tenant import Tenant
from domain.entities.user import User
from domain.value_objects.tenant_tier import TenantTier
from domain.value_objects.user_status import UserStatus
from infrastructure.adapters.argon2_hasher import Argon2Hasher
from shared.errors import AppError
from shared.ids import TenantId, UserId, mk_tenant_id, mk_user_id
from shared.result import Err, Ok


def _make_tenant(tenant_id: TenantId | None = None) -> Tenant:
    return Tenant(
        id=tenant_id or mk_tenant_id(),
        name="Test Library",
        slug="test-library",
        tier=TenantTier.FREE,
    )


def _make_user(user_id: UserId | None = None) -> User:
    return User(
        tenant_id=mk_tenant_id(),
        id=user_id or mk_user_id(),
        display_name="Test User",
        email="test@example.com",
        email_verified=False,
        status=UserStatus.UNVERIFIED,
    )


class TestRegisterUserUseCase:
    @pytest.fixture
    def mock_user_repo(self) -> AsyncMock:
        repo = AsyncMock()
        repo.get_by_email.return_value = Err(AppError.NOT_FOUND)
        repo.save.return_value = Ok(None)
        return repo

    @pytest.fixture
    def mock_tenant_repo(self) -> AsyncMock:
        repo = AsyncMock()
        repo.save.return_value = Ok(None)
        return repo

    @pytest.fixture
    def mock_email_port(self) -> AsyncMock:
        port = AsyncMock()
        port.send_verification_code.return_value = None
        return port

    @pytest.fixture
    def mock_token_store(self) -> AsyncMock:
        store = AsyncMock()
        store.setex.return_value = None
        return store

    @pytest.fixture
    def mock_hasher(self) -> MagicMock:
        hasher = MagicMock(spec=Argon2Hasher)
        hasher.hash.return_value = "$argon2id$v=19$m=65536,t=3,p=4$fakehash"
        return hasher

    @pytest.fixture
    def use_case(
        self,
        mock_user_repo: AsyncMock,
        mock_tenant_repo: AsyncMock,
        mock_email_port: AsyncMock,
        mock_token_store: AsyncMock,
        mock_hasher: MagicMock,
    ) -> RegisterUserUseCase:
        return RegisterUserUseCase(
            user_repo=mock_user_repo,
            tenant_repo=mock_tenant_repo,
            email_port=mock_email_port,
            token_store=mock_token_store,
            hasher=mock_hasher,
            verification_ttl_minutes=10,
        )

    async def test_registers_user_successfully(
        self,
        use_case: RegisterUserUseCase,
        mock_user_repo: AsyncMock,
        mock_tenant_repo: AsyncMock,
        mock_email_port: AsyncMock,
        mock_token_store: AsyncMock,
        mock_hasher: MagicMock,
    ) -> None:
        result = await use_case(
            RegisterUserInput(
                email="new@example.com",
                password="securepass123",
                display_name="New User",
                tenant_name="My Library",
            )
        )

        assert result.is_ok()
        output: RegisterUserOutput = result.unwrap()
        assert "sent to new@example.com" in output.message
        mock_hasher.hash.assert_called_once_with("securepass123")
        saved_user: User = mock_user_repo.save.call_args[0][0]
        assert saved_user.password_hash == "$argon2id$v=19$m=65536,t=3,p=4$fakehash"
        mock_tenant_repo.save.assert_awaited_once()
        mock_user_repo.save.assert_awaited_once()
        mock_token_store.setex.assert_awaited_once()
        mock_email_port.send_verification_code.assert_awaited_once()

    async def test_invalid_email_returns_error(
        self,
        use_case: RegisterUserUseCase,
    ) -> None:
        result = await use_case(RegisterUserInput(email="not-an-email"))
        assert result.is_err()
        assert result.error is AppError.INVALID_INPUT

    async def test_duplicate_email_returns_error(
        self,
        use_case: RegisterUserUseCase,
        mock_user_repo: AsyncMock,
    ) -> None:
        mock_user_repo.get_by_email.return_value = Ok(_make_user())
        result = await use_case(RegisterUserInput(email="existing@example.com", password="securepass123"))
        assert result.is_err()
        assert result.error is AppError.EMAIL_ALREADY_EXISTS

    async def test_register_with_password_happy_path(
        self,
        use_case: RegisterUserUseCase,
        mock_user_repo: AsyncMock,
        mock_hasher: MagicMock,
    ) -> None:
        result = await use_case(
            RegisterUserInput(
                email="pass@example.com",
                password="mypassword123",
                display_name="Pass User",
            )
        )
        assert result.is_ok()
        saved_user: User = mock_user_repo.save.call_args[0][0]
        assert saved_user.password_hash is not None
        assert saved_user.password_hash == "$argon2id$v=19$m=65536,t=3,p=4$fakehash"
        assert saved_user.email_verified is False

    async def test_register_with_short_password_returns_error(
        self,
        use_case: RegisterUserUseCase,
    ) -> None:
        result = await use_case(
            RegisterUserInput(
                email="short@example.com",
                password="1234567",
            )
        )
        assert result.is_err()
        assert result.error is AppError.INVALID_INPUT

    async def test_register_with_no_password_returns_invalid_input(
        self,
        use_case: RegisterUserUseCase,
        mock_user_repo: AsyncMock,
        mock_hasher: MagicMock,
    ) -> None:
        """Registration without a password is rejected (validation requires min 8 chars)."""
        result = await use_case(
            RegisterUserInput(
                email="nopass@example.com",
            )
        )
        assert result.is_err()
        assert result.error is AppError.INVALID_INPUT

    async def test_tenant_repo_failure_propagates(
        self,
        use_case: RegisterUserUseCase,
        mock_tenant_repo: AsyncMock,
    ) -> None:
        mock_tenant_repo.save.return_value = Err(AppError.UNAVAILABLE)
        result = await use_case(
            RegisterUserInput(
                email="test@example.com",
                password="securepass123",
                display_name="Test",
            )
        )
        assert result.is_err()
        assert result.error is AppError.UNAVAILABLE

    async def test_user_repo_failure_propagates(
        self,
        use_case: RegisterUserUseCase,
        mock_tenant_repo: AsyncMock,
        mock_user_repo: AsyncMock,
    ) -> None:
        mock_tenant_repo.save.return_value = Ok(None)
        mock_user_repo.save.return_value = Err(AppError.UNAVAILABLE)
        result = await use_case(
            RegisterUserInput(
                email="test@example.com",
                password="securepass123",
                display_name="Test",
            )
        )
        assert result.is_err()
        assert result.error is AppError.UNAVAILABLE

    async def test_email_send_failure_does_not_block(
        self,
        use_case: RegisterUserUseCase,
        mock_email_port: AsyncMock,
    ) -> None:
        mock_email_port.send_verification_code.side_effect = Exception("SMTP down")
        result = await use_case(
            RegisterUserInput(
                email="test@example.com",
                password="securepass123",
                display_name="Test",
            )
        )
        assert result.is_ok()

    async def test_email_is_stripped_and_lowered(
        self,
        use_case: RegisterUserUseCase,
        mock_user_repo: AsyncMock,
    ) -> None:
        result = await use_case(RegisterUserInput(email="  Test@Example.COM  ", password="securepass123"))
        assert result.is_ok()
        output: RegisterUserOutput = result.unwrap()
        assert "test@example.com" in output.message

    async def test_generates_tenant_with_free_tier(
        self,
        use_case: RegisterUserUseCase,
        mock_tenant_repo: AsyncMock,
    ) -> None:
        await use_case(RegisterUserInput(email="test@example.com", password="securepass123"))
        saved_tenant: Tenant = mock_tenant_repo.save.call_args[0][0]
        assert saved_tenant.tier is TenantTier.FREE
