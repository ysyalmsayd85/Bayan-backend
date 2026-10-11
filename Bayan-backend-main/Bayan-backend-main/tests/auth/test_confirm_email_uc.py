"""Tests for ConfirmEmailUseCase — S5 email verification."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from application.use_cases.auth.confirm_email_uc import (
    ConfirmEmailInput,
    ConfirmEmailOutput,
    ConfirmEmailUseCase,
)
from domain.entities.user import User
from domain.value_objects.user_status import UserStatus
from shared.errors import AppError
from shared.ids import UserId, mk_tenant_id, mk_user_id
from shared.result import Err, Ok


def _make_user(
    user_id: UserId | None = None,
    email_verified: bool = False,
) -> User:
    return User(
        tenant_id=mk_tenant_id(),
        id=user_id or mk_user_id(),
        display_name="Test User",
        email="test@example.com",
        email_verified=email_verified,
        status=UserStatus.UNVERIFIED if not email_verified else UserStatus.ACTIVE,
    )


class TestConfirmEmailUseCase:
    @pytest.fixture
    def mock_user_repo(self) -> AsyncMock:
        repo = AsyncMock()
        repo.get_by_id.return_value = Ok(_make_user(email_verified=False))
        repo.save.return_value = Ok(None)
        return repo

    @pytest.fixture
    def mock_token_store(self) -> AsyncMock:
        store = AsyncMock()
        store.get.return_value = str(mk_user_id())
        store.delete.return_value = None
        return store

    @pytest.fixture
    def use_case(
        self,
        mock_user_repo: AsyncMock,
        mock_token_store: AsyncMock,
    ) -> ConfirmEmailUseCase:
        return ConfirmEmailUseCase(
            user_repo=mock_user_repo,
            token_store=mock_token_store,
        )

    async def test_confirms_email_successfully(
        self,
        use_case: ConfirmEmailUseCase,
        mock_user_repo: AsyncMock,
        mock_token_store: AsyncMock,
    ) -> None:
        user_id = mk_user_id()
        mock_token_store.get.return_value = str(user_id)
        mock_user_repo.get_by_id.return_value = Ok(
            _make_user(
                user_id=user_id,
                email_verified=False,
            )
        )

        result = await use_case(
            ConfirmEmailInput(
                email="test@example.com",
                code="123456",
            )
        )
        assert result.is_ok()
        output: ConfirmEmailOutput = result.unwrap()
        assert output.verified is True
        assert output.user_id == user_id
        mock_token_store.delete.assert_awaited_once()
        mock_user_repo.save.assert_awaited_once()

    async def test_invalid_code_returns_error(
        self,
        use_case: ConfirmEmailUseCase,
        mock_token_store: AsyncMock,
    ) -> None:
        mock_token_store.get.return_value = None
        result = await use_case(
            ConfirmEmailInput(
                email="test@example.com",
                code="wrong",
            )
        )
        assert result.is_err()
        assert result.error is AppError.VERIFICATION_CODE_INVALID

    async def test_already_verified_returns_ok(
        self,
        use_case: ConfirmEmailUseCase,
        mock_user_repo: AsyncMock,
        mock_token_store: AsyncMock,
    ) -> None:
        user_id = mk_user_id()
        mock_token_store.get.return_value = str(user_id)
        mock_user_repo.get_by_id.return_value = Ok(
            _make_user(
                user_id=user_id,
                email_verified=True,
            )
        )

        result = await use_case(
            ConfirmEmailInput(
                email="test@example.com",
                code="123456",
            )
        )
        assert result.is_ok()
        output: ConfirmEmailOutput = result.unwrap()
        assert output.verified is True
        mock_user_repo.save.assert_not_awaited()

    async def test_user_not_found_returns_error(
        self,
        use_case: ConfirmEmailUseCase,
        mock_user_repo: AsyncMock,
        mock_token_store: AsyncMock,
    ) -> None:
        mock_token_store.get.return_value = str(mk_user_id())
        mock_user_repo.get_by_id.return_value = Err(AppError.NOT_FOUND)
        result = await use_case(
            ConfirmEmailInput(
                email="test@example.com",
                code="123456",
            )
        )
        assert result.is_err()
        assert result.error is AppError.NOT_FOUND

    async def test_save_failure_returns_error(
        self,
        use_case: ConfirmEmailUseCase,
        mock_user_repo: AsyncMock,
        mock_token_store: AsyncMock,
    ) -> None:
        mock_token_store.get.return_value = str(mk_user_id())
        mock_user_repo.get_by_id.return_value = Ok(_make_user(email_verified=False))
        mock_user_repo.save.return_value = Err(AppError.UNAVAILABLE)
        result = await use_case(
            ConfirmEmailInput(
                email="test@example.com",
                code="123456",
            )
        )
        assert result.is_err()
        assert result.error is AppError.UNAVAILABLE

    async def test_email_is_stripped_and_lowered(
        self,
        use_case: ConfirmEmailUseCase,
        mock_token_store: AsyncMock,
    ) -> None:
        mock_token_store.get.return_value = str(mk_user_id())
        result = await use_case(
            ConfirmEmailInput(
                email="  TEST@EXAMPLE.COM  ",
                code="123456",
            )
        )
        assert result.is_ok()
        assert result.unwrap().verified is True
