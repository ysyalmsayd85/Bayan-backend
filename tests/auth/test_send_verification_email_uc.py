"""Tests for SendVerificationEmailUseCase — S5 email verification."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from application.use_cases.auth.send_verification_email_uc import (
    SendVerificationEmailInput,
    SendVerificationEmailOutput,
    SendVerificationEmailUseCase,
)
from domain.entities.user import User
from domain.value_objects.user_status import UserStatus
from shared.errors import AppError
from shared.ids import mk_tenant_id, mk_user_id
from shared.result import Err, Ok


def _make_user(email_verified: bool = False) -> User:
    return User(
        tenant_id=mk_tenant_id(),
        id=mk_user_id(),
        display_name="Test User",
        email="test@example.com",
        email_verified=email_verified,
        status=UserStatus.UNVERIFIED,
    )


class TestSendVerificationEmailUseCase:
    @pytest.fixture
    def mock_user_repo(self) -> AsyncMock:
        repo = AsyncMock()
        repo.get_by_email.return_value = Ok(_make_user(email_verified=False))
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
    def use_case(
        self,
        mock_user_repo: AsyncMock,
        mock_email_port: AsyncMock,
        mock_token_store: AsyncMock,
    ) -> SendVerificationEmailUseCase:
        return SendVerificationEmailUseCase(
            user_repo=mock_user_repo,
            email_port=mock_email_port,
            token_store=mock_token_store,
            verification_ttl_minutes=10,
        )

    async def test_sends_verification_email(
        self,
        use_case: SendVerificationEmailUseCase,
        mock_email_port: AsyncMock,
        mock_token_store: AsyncMock,
    ) -> None:
        result = await use_case(SendVerificationEmailInput(email="test@example.com"))
        assert result.is_ok()
        output: SendVerificationEmailOutput = result.unwrap()
        assert "sent to test@example.com" in output.message
        mock_token_store.setex.assert_awaited_once()
        mock_email_port.send_verification_code.assert_awaited_once()

    async def test_user_not_found_returns_success(
        self,
        use_case: SendVerificationEmailUseCase,
        mock_user_repo: AsyncMock,
    ) -> None:
        """H-005: Non-existent email returns success to prevent user enumeration."""
        mock_user_repo.get_by_email.return_value = Err(AppError.NOT_FOUND)
        result = await use_case(SendVerificationEmailInput(email="missing@example.com"))
        assert result.is_ok()
        assert "exists" in result.unwrap().message.lower()

    async def test_already_verified_returns_error(
        self,
        use_case: SendVerificationEmailUseCase,
        mock_user_repo: AsyncMock,
    ) -> None:
        mock_user_repo.get_by_email.return_value = Ok(_make_user(email_verified=True))
        result = await use_case(SendVerificationEmailInput(email="verified@example.com"))
        assert result.is_err()
        assert result.error is AppError.EMAIL_ALREADY_VERIFIED

    async def test_email_send_failure_returns_error(
        self,
        use_case: SendVerificationEmailUseCase,
        mock_email_port: AsyncMock,
    ) -> None:
        mock_email_port.send_verification_code.side_effect = Exception("SMTP down")
        result = await use_case(SendVerificationEmailInput(email="test@example.com"))
        assert result.is_err()
        assert result.error is AppError.UNAVAILABLE
