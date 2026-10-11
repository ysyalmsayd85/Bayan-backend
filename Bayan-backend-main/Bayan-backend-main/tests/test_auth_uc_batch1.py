"""Comprehensive unit tests for auth use cases batch 1.

Covers:
  - LinkEmailUseCase
  - Disable2faUseCase
  - ChangeEmailUseCase
  - ResetPasswordUseCase
  - ConfirmEmailUseCase
  - ChangePasswordUseCase
  - ForgotPasswordUseCase
"""

from __future__ import annotations

import sys
from unittest.mock import AsyncMock, Mock, patch

import pytest

from application.use_cases.auth.change_email_use_case import (
    ChangeEmailInput,
    ChangeEmailOutput,
    ChangeEmailUseCase,
)
from application.use_cases.auth.change_password_use_case import (
    ChangePasswordInput,
    ChangePasswordOutput,
    ChangePasswordUseCase,
)
from application.use_cases.auth.confirm_email_uc import (
    ConfirmEmailInput,
    ConfirmEmailOutput,
    ConfirmEmailUseCase,
)
from application.use_cases.auth.disable_2fa_use_case import (
    Disable2faInput,
    Disable2faOutput,
    Disable2faUseCase,
)
from application.use_cases.auth.forgot_password_use_case import (
    ForgotPasswordInput,
    ForgotPasswordOutput,
    ForgotPasswordUseCase,
)
from application.use_cases.auth.link_email_uc import (
    LinkEmailInput,
    LinkEmailOutput,
    LinkEmailUseCase,
)
from application.use_cases.auth.reset_password_use_case import (
    ResetPasswordInput,
    ResetPasswordOutput,
    ResetPasswordUseCase,
)
from domain.entities.recovery_code import RecoveryCode
from domain.entities.user import User
from domain.entities.user_totp import UserTotp
from domain.value_objects.user_status import UserStatus
from shared.errors import AppError
from shared.ids import RecoveryCodeId, TenantId, UserId
from shared.result import Err, Ok
from shared.time_utils import utc_now

# ═══════════════════════════════════════════════════════════════════
# Shared helpers
# ═══════════════════════════════════════════════════════════════════

_VALID_UUID = "00000000-0000-0000-0000-000000000001"


def _make_user(
    user_id: str = "usr1",
    tenant_id: str = "t1",
    email: str | None = "a@b.com",
    email_verified: bool = False,
    password_hash: str | None = "hashed_pwd",
    status: UserStatus = UserStatus.ACTIVE,
) -> User:
    return User(
        tenant_id=TenantId(tenant_id),
        id=UserId(user_id),
        display_name="Test User",
        email=email,
        email_verified=email_verified,
        password_hash=password_hash,
        status=status,
        created_at=utc_now(),
        updated_at=utc_now(),
    )


# ═══════════════════════════════════════════════════════════════════
# Shared fixtures
# ═══════════════════════════════════════════════════════════════════


@pytest.fixture
def user_repo() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def email_port() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def token_store() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def hasher() -> Mock:
    m = Mock()
    m.hash.return_value = "new_hashed_value"
    m.verify.return_value = False
    return m


@pytest.fixture
def session_repo() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def totp_repo() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def recovery_code_repo() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def encryptor() -> Mock:
    m = Mock()
    m.decrypt.return_value = "plaintext_secret"
    return m


# ═══════════════════════════════════════════════════════════════════
# A. LinkEmailUseCase
# ═══════════════════════════════════════════════════════════════════


class TestLinkEmailUseCase:
    """LinkEmailUseCase — link an email to a user account."""

    async def test_success(
        self,
        user_repo: AsyncMock,
        email_port: AsyncMock,
        token_store: AsyncMock,
        hasher: Mock,
    ) -> None:
        user = _make_user(email=None)
        user_repo.get_by_id.return_value = Ok(user)
        user_repo.get_by_email.return_value = Err(AppError.NOT_FOUND)
        user_repo.save.return_value = Ok(None)
        hasher.hash.return_value = "password_hash"

        uc = LinkEmailUseCase(
            user_repo=user_repo,
            email_port=email_port,
            token_store=token_store,
            hasher=hasher,
        )
        inp = LinkEmailInput(user_id=user.id, email="new@b.com", password="pass1234")
        result = await uc(inp)

        assert result.is_ok()
        output = result.unwrap()
        assert isinstance(output, LinkEmailOutput)
        assert output.user_id == user.id
        assert "successfully" in output.message
        user_repo.get_by_id.assert_awaited_once_with(user.id)
        user_repo.get_by_email.assert_awaited_once()
        user_repo.save.assert_awaited_once()
        email_port.send_verification_code.assert_awaited_once()
        token_store.setex.assert_awaited_once()

    async def test_success_without_email_port(
        self,
        user_repo: AsyncMock,
        hasher: Mock,
    ) -> None:
        user = _make_user(email=None)
        user_repo.get_by_id.return_value = Ok(user)
        user_repo.get_by_email.return_value = Err(AppError.NOT_FOUND)
        user_repo.save.return_value = Ok(None)
        hasher.hash.return_value = "password_hash"

        uc = LinkEmailUseCase(user_repo=user_repo, hasher=hasher)
        inp = LinkEmailInput(user_id=user.id, email="new@b.com", password="pass1234")
        result = await uc(inp)

        assert result.is_ok()

    async def test_user_not_found(
        self,
        user_repo: AsyncMock,
        hasher: Mock,
    ) -> None:
        user_repo.get_by_id.return_value = Err(AppError.NOT_FOUND)

        uc = LinkEmailUseCase(user_repo=user_repo, hasher=hasher)
        inp = LinkEmailInput(user_id=UserId("usr1"), email="new@b.com", password="pass1234")
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.NOT_FOUND

    async def test_email_already_linked(
        self,
        user_repo: AsyncMock,
        hasher: Mock,
    ) -> None:
        user = _make_user(email="existing@b.com")
        user_repo.get_by_id.return_value = Ok(user)

        uc = LinkEmailUseCase(user_repo=user_repo, hasher=hasher)
        inp = LinkEmailInput(user_id=user.id, email="new@b.com", password="pass1234")
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.CONFLICT

    async def test_email_already_exists(
        self,
        user_repo: AsyncMock,
        hasher: Mock,
    ) -> None:
        user = _make_user(email=None)
        user_repo.get_by_id.return_value = Ok(user)
        user_repo.get_by_email.return_value = Ok(_make_user(email="taken@b.com"))

        uc = LinkEmailUseCase(user_repo=user_repo, hasher=hasher)
        inp = LinkEmailInput(user_id=user.id, email="taken@b.com", password="pass1234")
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.EMAIL_ALREADY_EXISTS

    async def test_repo_save_error(
        self,
        user_repo: AsyncMock,
        hasher: Mock,
    ) -> None:
        user = _make_user(email=None)
        user_repo.get_by_id.return_value = Ok(user)
        user_repo.get_by_email.return_value = Err(AppError.NOT_FOUND)
        user_repo.save.return_value = Err(AppError.UNAVAILABLE)
        hasher.hash.return_value = "password_hash"

        uc = LinkEmailUseCase(user_repo=user_repo, hasher=hasher)
        inp = LinkEmailInput(user_id=user.id, email="new@b.com", password="pass1234")
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.UNAVAILABLE

    async def test_invalid_input_empty_email(
        self,
        user_repo: AsyncMock,
        hasher: Mock,
    ) -> None:
        uc = LinkEmailUseCase(user_repo=user_repo, hasher=hasher)
        inp = LinkEmailInput(user_id=UserId("usr1"), email="", password="pass1234")
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.INVALID_INPUT

    async def test_invalid_input_no_at_sign(
        self,
        user_repo: AsyncMock,
        hasher: Mock,
    ) -> None:
        uc = LinkEmailUseCase(user_repo=user_repo, hasher=hasher)
        inp = LinkEmailInput(user_id=UserId("usr1"), email="notanemail", password="pass1234")
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.INVALID_INPUT

    async def test_invalid_input_short_password(
        self,
        user_repo: AsyncMock,
        hasher: Mock,
    ) -> None:
        user = _make_user(email=None)
        user_repo.get_by_id.return_value = Ok(user)

        uc = LinkEmailUseCase(user_repo=user_repo, hasher=hasher)
        inp = LinkEmailInput(user_id=user.id, email="new@b.com", password="short")
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.INVALID_INPUT


# ═══════════════════════════════════════════════════════════════════
# B. Disable2faUseCase
# ═══════════════════════════════════════════════════════════════════


class TestDisable2faUseCase:
    """Disable2faUseCase — disable TOTP 2FA after verifying code + password."""

    async def test_success(
        self,
        user_repo: AsyncMock,
        totp_repo: AsyncMock,
        recovery_code_repo: AsyncMock,
        hasher: Mock,
        encryptor: Mock,
    ) -> None:
        user = _make_user(password_hash="hashed_pwd")
        user_repo.get_by_id.return_value = Ok(user)
        hasher.verify.side_effect = [True, True]  # password + totp code

        totp = UserTotp(user_id=user.id, secret_encrypted="encrypted", enabled=True)
        totp_repo.get_by_user_id.return_value = Ok(totp)
        totp_repo.delete.return_value = Ok(None)
        recovery_code_repo.delete_all_for_user.return_value = Ok(None)

        mock_pyotp = Mock()
        mock_totp = Mock()
        mock_totp.verify.return_value = True
        mock_pyotp.TOTP.return_value = mock_totp

        with patch.dict("sys.modules", {"pyotp": mock_pyotp}):
            uc = Disable2faUseCase(
                totp_repo=totp_repo,
                recovery_code_repo=recovery_code_repo,
                user_repo=user_repo,
                hasher=hasher,
                encryptor=encryptor,
            )
            inp = Disable2faInput(user_id=user.id, code="123456", password="mypassword")
            result = await uc(inp)

        assert result.is_ok()
        output = result.unwrap()
        assert isinstance(output, Disable2faOutput)
        assert "disabled" in output.message
        totp_repo.delete.assert_awaited_once_with(user.id)
        recovery_code_repo.delete_all_for_user.assert_awaited_once_with(user.id)

    async def test_success_with_recovery_code(
        self,
        user_repo: AsyncMock,
        totp_repo: AsyncMock,
        recovery_code_repo: AsyncMock,
        hasher: Mock,
        encryptor: Mock,
    ) -> None:
        user = _make_user(password_hash="hashed_pwd")
        user_repo.get_by_id.return_value = Ok(user)
        hasher.verify.side_effect = [True, True]  # password + recovery code match

        totp = UserTotp(user_id=user.id, secret_encrypted="encrypted", enabled=True)
        totp_repo.get_by_user_id.return_value = Ok(totp)
        totp_repo.delete.return_value = Ok(None)
        recovery_code_repo.delete_all_for_user.return_value = Ok(None)

        rc = RecoveryCode(
            id=RecoveryCodeId("rc1"),
            user_id=user.id,
            code_hash="code_hash_1",
        )
        recovery_code_repo.get_unused_by_user_id.return_value = Ok([rc])
        recovery_code_repo.find_and_mark_used.return_value = Ok(rc)

        mock_pyotp = Mock()
        mock_totp = Mock()
        mock_totp.verify.return_value = False
        mock_pyotp.TOTP.return_value = mock_totp

        with patch.dict("sys.modules", {"pyotp": mock_pyotp}):
            uc = Disable2faUseCase(
                totp_repo=totp_repo,
                recovery_code_repo=recovery_code_repo,
                user_repo=user_repo,
                hasher=hasher,
                encryptor=encryptor,
            )
            inp = Disable2faInput(user_id=user.id, code="recovery-code", password="mypassword")
            result = await uc(inp)

        assert result.is_ok()
        recovery_code_repo.find_and_mark_used.assert_awaited_once_with(user.id, rc.code_hash)

    async def test_user_not_found(
        self,
        user_repo: AsyncMock,
        totp_repo: AsyncMock,
        recovery_code_repo: AsyncMock,
        hasher: Mock,
        encryptor: Mock,
    ) -> None:
        user_repo.get_by_id.return_value = Err(AppError.NOT_FOUND)

        uc = Disable2faUseCase(
            totp_repo=totp_repo,
            recovery_code_repo=recovery_code_repo,
            user_repo=user_repo,
            hasher=hasher,
            encryptor=encryptor,
        )
        inp = Disable2faInput(user_id=UserId("usr1"), code="123456", password="pwd")
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.NOT_FOUND

    async def test_no_password_hash(
        self,
        user_repo: AsyncMock,
        totp_repo: AsyncMock,
        recovery_code_repo: AsyncMock,
        hasher: Mock,
        encryptor: Mock,
    ) -> None:
        user = _make_user(password_hash=None)
        user_repo.get_by_id.return_value = Ok(user)

        uc = Disable2faUseCase(
            totp_repo=totp_repo,
            recovery_code_repo=recovery_code_repo,
            user_repo=user_repo,
            hasher=hasher,
            encryptor=encryptor,
        )
        inp = Disable2faInput(user_id=user.id, code="123456", password="pwd")
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.FORBIDDEN

    async def test_wrong_password(
        self,
        user_repo: AsyncMock,
        totp_repo: AsyncMock,
        recovery_code_repo: AsyncMock,
        hasher: Mock,
        encryptor: Mock,
    ) -> None:
        user = _make_user(password_hash="hashed_pwd")
        user_repo.get_by_id.return_value = Ok(user)
        hasher.verify.return_value = False  # password mismatch

        uc = Disable2faUseCase(
            totp_repo=totp_repo,
            recovery_code_repo=recovery_code_repo,
            user_repo=user_repo,
            hasher=hasher,
            encryptor=encryptor,
        )
        inp = Disable2faInput(user_id=user.id, code="123456", password="wrong")
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.FORBIDDEN

    async def test_2fa_already_disabled(
        self,
        user_repo: AsyncMock,
        totp_repo: AsyncMock,
        recovery_code_repo: AsyncMock,
        hasher: Mock,
        encryptor: Mock,
    ) -> None:
        user = _make_user(password_hash="hashed_pwd")
        user_repo.get_by_id.return_value = Ok(user)
        hasher.verify.return_value = True

        totp = UserTotp(user_id=user.id, secret_encrypted="encrypted", enabled=False)
        totp_repo.get_by_user_id.return_value = Ok(totp)

        uc = Disable2faUseCase(
            totp_repo=totp_repo,
            recovery_code_repo=recovery_code_repo,
            user_repo=user_repo,
            hasher=hasher,
            encryptor=encryptor,
        )
        inp = Disable2faInput(user_id=user.id, code="123456", password="mypassword")
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.NOT_FOUND

    async def test_totp_not_found(
        self,
        user_repo: AsyncMock,
        totp_repo: AsyncMock,
        recovery_code_repo: AsyncMock,
        hasher: Mock,
        encryptor: Mock,
    ) -> None:
        user = _make_user(password_hash="hashed_pwd")
        user_repo.get_by_id.return_value = Ok(user)
        hasher.verify.return_value = True
        totp_repo.get_by_user_id.return_value = Ok(None)

        uc = Disable2faUseCase(
            totp_repo=totp_repo,
            recovery_code_repo=recovery_code_repo,
            user_repo=user_repo,
            hasher=hasher,
            encryptor=encryptor,
        )
        inp = Disable2faInput(user_id=user.id, code="123456", password="mypassword")
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.NOT_FOUND

    async def test_totp_repo_error(
        self,
        user_repo: AsyncMock,
        totp_repo: AsyncMock,
        recovery_code_repo: AsyncMock,
        hasher: Mock,
        encryptor: Mock,
    ) -> None:
        user = _make_user(password_hash="hashed_pwd")
        user_repo.get_by_id.return_value = Ok(user)
        hasher.verify.return_value = True
        totp_repo.get_by_user_id.return_value = Err(AppError.UNAVAILABLE)

        uc = Disable2faUseCase(
            totp_repo=totp_repo,
            recovery_code_repo=recovery_code_repo,
            user_repo=user_repo,
            hasher=hasher,
            encryptor=encryptor,
        )
        inp = Disable2faInput(user_id=user.id, code="123456", password="mypassword")
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.UNAVAILABLE

    async def test_invalid_code(
        self,
        user_repo: AsyncMock,
        totp_repo: AsyncMock,
        recovery_code_repo: AsyncMock,
        hasher: Mock,
        encryptor: Mock,
    ) -> None:
        user = _make_user(password_hash="hashed_pwd")
        user_repo.get_by_id.return_value = Ok(user)
        hasher.verify.return_value = True

        totp = UserTotp(user_id=user.id, secret_encrypted="encrypted", enabled=True)
        totp_repo.get_by_user_id.return_value = Ok(totp)
        recovery_code_repo.get_unused_by_user_id.return_value = Ok([])

        mock_pyotp = Mock()
        mock_totp = Mock()
        mock_totp.verify.return_value = False
        mock_pyotp.TOTP.return_value = mock_totp

        with patch.dict("sys.modules", {"pyotp": mock_pyotp}):
            uc = Disable2faUseCase(
                totp_repo=totp_repo,
                recovery_code_repo=recovery_code_repo,
                user_repo=user_repo,
                hasher=hasher,
                encryptor=encryptor,
            )
            inp = Disable2faInput(user_id=user.id, code="000000", password="mypassword")
            result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.VERIFICATION_CODE_INVALID

    async def test_delete_totp_error(
        self,
        user_repo: AsyncMock,
        totp_repo: AsyncMock,
        recovery_code_repo: AsyncMock,
        hasher: Mock,
        encryptor: Mock,
    ) -> None:
        user = _make_user(password_hash="hashed_pwd")
        user_repo.get_by_id.return_value = Ok(user)
        hasher.verify.return_value = True

        totp = UserTotp(user_id=user.id, secret_encrypted="encrypted", enabled=True)
        totp_repo.get_by_user_id.return_value = Ok(totp)
        totp_repo.delete.return_value = Err(AppError.UNAVAILABLE)

        mock_pyotp = Mock()
        mock_totp = Mock()
        mock_totp.verify.return_value = True
        mock_pyotp.TOTP.return_value = mock_totp

        with patch.dict("sys.modules", {"pyotp": mock_pyotp}):
            uc = Disable2faUseCase(
                totp_repo=totp_repo,
                recovery_code_repo=recovery_code_repo,
                user_repo=user_repo,
                hasher=hasher,
                encryptor=encryptor,
            )
            inp = Disable2faInput(user_id=user.id, code="123456", password="mypassword")
            result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.UNAVAILABLE


# ═══════════════════════════════════════════════════════════════════
# C. ChangeEmailUseCase
# ═══════════════════════════════════════════════════════════════════


class TestChangeEmailUseCase:
    """ChangeEmailUseCase — request an email change via verification code."""

    async def test_success(
        self,
        user_repo: AsyncMock,
        email_port: AsyncMock,
    ) -> None:
        user = _make_user(email="old@b.com")
        user_repo.get_by_email.return_value = Err(AppError.NOT_FOUND)
        user_repo.get_by_id.return_value = Ok(user)
        user_repo.save.return_value = Ok(None)

        uc = ChangeEmailUseCase(user_repo=user_repo, email_port=email_port)
        inp = ChangeEmailInput(user_id=user.id, new_email="new@b.com")
        result = await uc(inp)

        assert result.is_ok()
        output = result.unwrap()
        assert isinstance(output, ChangeEmailOutput)
        assert "Verification code sent" in output.message
        user_repo.save.assert_awaited_once()
        email_port.send_verification_code.assert_awaited_once()

    async def test_user_not_found(
        self,
        user_repo: AsyncMock,
        email_port: AsyncMock,
    ) -> None:
        user_repo.get_by_email.return_value = Err(AppError.NOT_FOUND)
        user_repo.get_by_id.return_value = Err(AppError.NOT_FOUND)

        uc = ChangeEmailUseCase(user_repo=user_repo, email_port=email_port)
        inp = ChangeEmailInput(user_id=UserId("usr1"), new_email="new@b.com")
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.NOT_FOUND

    async def test_email_already_taken(
        self,
        user_repo: AsyncMock,
        email_port: AsyncMock,
    ) -> None:
        existing = _make_user(user_id="other", email="taken@b.com")
        user_repo.get_by_email.return_value = Ok(existing)

        uc = ChangeEmailUseCase(user_repo=user_repo, email_port=email_port)
        inp = ChangeEmailInput(user_id=UserId("usr1"), new_email="taken@b.com")
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.EMAIL_ALREADY_EXISTS

    async def test_email_same_as_current(
        self,
        user_repo: AsyncMock,
        email_port: AsyncMock,
    ) -> None:
        user = _make_user(email="same@b.com")
        user_repo.get_by_email.return_value = Err(AppError.NOT_FOUND)
        user_repo.get_by_id.return_value = Ok(user)

        uc = ChangeEmailUseCase(user_repo=user_repo, email_port=email_port)
        inp = ChangeEmailInput(user_id=user.id, new_email="same@b.com")
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.CONFLICT

    async def test_repo_save_error(
        self,
        user_repo: AsyncMock,
        email_port: AsyncMock,
    ) -> None:
        user = _make_user(email="old@b.com")
        user_repo.get_by_email.return_value = Err(AppError.NOT_FOUND)
        user_repo.get_by_id.return_value = Ok(user)
        user_repo.save.return_value = Err(AppError.UNAVAILABLE)

        uc = ChangeEmailUseCase(user_repo=user_repo, email_port=email_port)
        inp = ChangeEmailInput(user_id=user.id, new_email="new@b.com")
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.UNAVAILABLE

    async def test_email_port_swallows_exception(
        self,
        user_repo: AsyncMock,
        email_port: AsyncMock,
    ) -> None:
        user = _make_user(email="old@b.com")
        user_repo.get_by_email.return_value = Err(AppError.NOT_FOUND)
        user_repo.get_by_id.return_value = Ok(user)
        user_repo.save.return_value = Ok(None)
        email_port.send_verification_code.side_effect = RuntimeError("SMTP down")

        uc = ChangeEmailUseCase(user_repo=user_repo, email_port=email_port)
        inp = ChangeEmailInput(user_id=user.id, new_email="new@b.com")
        result = await uc(inp)

        assert result.is_ok()


# ═══════════════════════════════════════════════════════════════════
# D. ResetPasswordUseCase
# ═══════════════════════════════════════════════════════════════════


class TestResetPasswordUseCase:
    """ResetPasswordUseCase — reset password using a token."""

    async def test_success(
        self,
        user_repo: AsyncMock,
        session_repo: AsyncMock,
        token_store: AsyncMock,
        hasher: Mock,
    ) -> None:
        token_store.consume.return_value = _VALID_UUID
        user = _make_user()
        user_repo.get_by_id.return_value = Ok(user)
        user_repo.save.return_value = Ok(None)
        session_repo.revoke_all_for_user.return_value = Ok(2)

        uc = ResetPasswordUseCase(
            user_repo=user_repo,
            session_repo=session_repo,
            token_store=token_store,
            hasher=hasher,
        )
        inp = ResetPasswordInput(token="valid-token", new_password="newpass123")
        result = await uc(inp)

        assert result.is_ok()
        output = result.unwrap()
        assert isinstance(output, ResetPasswordOutput)
        assert "successfully" in output.message
        token_store.consume.assert_awaited_once_with("reset:valid-token")
        user_repo.save.assert_awaited_once()
        session_repo.revoke_all_for_user.assert_awaited_once()

    async def test_token_expired(
        self,
        user_repo: AsyncMock,
        session_repo: AsyncMock,
        token_store: AsyncMock,
        hasher: Mock,
    ) -> None:
        token_store.consume.return_value = None

        uc = ResetPasswordUseCase(
            user_repo=user_repo,
            session_repo=session_repo,
            token_store=token_store,
            hasher=hasher,
        )
        inp = ResetPasswordInput(token="bad-token", new_password="newpass123")
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.TOKEN_EXPIRED

    async def test_user_not_found(
        self,
        user_repo: AsyncMock,
        session_repo: AsyncMock,
        token_store: AsyncMock,
        hasher: Mock,
    ) -> None:
        token_store.consume.return_value = _VALID_UUID
        user_repo.get_by_id.return_value = Err(AppError.NOT_FOUND)

        uc = ResetPasswordUseCase(
            user_repo=user_repo,
            session_repo=session_repo,
            token_store=token_store,
            hasher=hasher,
        )
        inp = ResetPasswordInput(token="valid-token", new_password="newpass123")
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.TOKEN_EXPIRED

    async def test_invalid_password_short(
        self,
        user_repo: AsyncMock,
        session_repo: AsyncMock,
        token_store: AsyncMock,
        hasher: Mock,
    ) -> None:
        token_store.consume.return_value = _VALID_UUID
        user = _make_user()
        user_repo.get_by_id.return_value = Ok(user)

        uc = ResetPasswordUseCase(
            user_repo=user_repo,
            session_repo=session_repo,
            token_store=token_store,
            hasher=hasher,
        )
        inp = ResetPasswordInput(token="valid-token", new_password="short")
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.INVALID_INPUT

    async def test_repo_save_error(
        self,
        user_repo: AsyncMock,
        session_repo: AsyncMock,
        token_store: AsyncMock,
        hasher: Mock,
    ) -> None:
        token_store.consume.return_value = _VALID_UUID
        user = _make_user()
        user_repo.get_by_id.return_value = Ok(user)
        user_repo.save.return_value = Err(AppError.UNAVAILABLE)

        uc = ResetPasswordUseCase(
            user_repo=user_repo,
            session_repo=session_repo,
            token_store=token_store,
            hasher=hasher,
        )
        inp = ResetPasswordInput(token="valid-token", new_password="newpass123")
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.UNAVAILABLE


# ═══════════════════════════════════════════════════════════════════
# E. ConfirmEmailUseCase
# ═══════════════════════════════════════════════════════════════════


class TestConfirmEmailUseCase:
    """ConfirmEmailUseCase — confirm email via verification code."""

    async def test_success(
        self,
        user_repo: AsyncMock,
        token_store: AsyncMock,
    ) -> None:
        token_store.get.return_value = "usr1"
        user = _make_user(email="a@b.com", email_verified=False)
        user_repo.get_by_id.return_value = Ok(user)
        user_repo.save.return_value = Ok(None)

        uc = ConfirmEmailUseCase(user_repo=user_repo, token_store=token_store)
        inp = ConfirmEmailInput(email="a@b.com", code="123456")
        result = await uc(inp)

        assert result.is_ok()
        output = result.unwrap()
        assert isinstance(output, ConfirmEmailOutput)
        assert output.verified is True
        assert output.user_id == user.id
        token_store.get.assert_awaited_once()
        token_store.delete.assert_awaited_once()

    async def test_user_not_found(
        self,
        user_repo: AsyncMock,
        token_store: AsyncMock,
    ) -> None:
        token_store.get.return_value = "unknown_id"
        user_repo.get_by_id.return_value = Err(AppError.NOT_FOUND)

        uc = ConfirmEmailUseCase(user_repo=user_repo, token_store=token_store)
        inp = ConfirmEmailInput(email="a@b.com", code="123456")
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.NOT_FOUND

    async def test_wrong_code(
        self,
        user_repo: AsyncMock,
        token_store: AsyncMock,
    ) -> None:
        token_store.get.return_value = None

        uc = ConfirmEmailUseCase(user_repo=user_repo, token_store=token_store)
        inp = ConfirmEmailInput(email="a@b.com", code="000000")
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.VERIFICATION_CODE_INVALID

    async def test_already_verified(
        self,
        user_repo: AsyncMock,
        token_store: AsyncMock,
    ) -> None:
        token_store.get.return_value = "usr1"
        user = _make_user(email="a@b.com", email_verified=True)
        user_repo.get_by_id.return_value = Ok(user)

        uc = ConfirmEmailUseCase(user_repo=user_repo, token_store=token_store)
        inp = ConfirmEmailInput(email="a@b.com", code="123456")
        result = await uc(inp)

        assert result.is_ok()
        assert result.unwrap().verified is True
        user_repo.save.assert_not_called()

    async def test_repo_save_error(
        self,
        user_repo: AsyncMock,
        token_store: AsyncMock,
    ) -> None:
        token_store.get.return_value = "usr1"
        user = _make_user(email="a@b.com", email_verified=False)
        user_repo.get_by_id.return_value = Ok(user)
        user_repo.save.return_value = Err(AppError.UNAVAILABLE)

        uc = ConfirmEmailUseCase(user_repo=user_repo, token_store=token_store)
        inp = ConfirmEmailInput(email="a@b.com", code="123456")
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.UNAVAILABLE


# ═══════════════════════════════════════════════════════════════════
# F. ChangePasswordUseCase
# ═══════════════════════════════════════════════════════════════════


class TestChangePasswordUseCase:
    """ChangePasswordUseCase — change password and revoke other sessions."""

    async def test_success(
        self,
        user_repo: AsyncMock,
        session_repo: AsyncMock,
        hasher: Mock,
    ) -> None:
        user = _make_user(password_hash="old_hash")
        user_repo.get_by_id.return_value = Ok(user)
        user_repo.save.return_value = Ok(None)
        session_repo.revoke_all_for_user.return_value = Ok(1)
        hasher.verify.side_effect = [True, False]  # current OK, new different
        hasher.hash.return_value = "new_hash"
        hasher.needs_rehash.return_value = False  # no param refresh in this path

        uc = ChangePasswordUseCase(
            user_repo=user_repo,
            session_repo=session_repo,
            hasher=hasher,
        )
        inp = ChangePasswordInput(
            user_id=user.id,
            current_password="old_pwd",
            new_password="new_pwd_123",
        )
        result = await uc(inp)

        assert result.is_ok()
        output = result.unwrap()
        assert isinstance(output, ChangePasswordOutput)
        assert "successfully" in output.message
        user_repo.save.assert_awaited_once()
        session_repo.revoke_all_for_user.assert_awaited_once_with(user.id)

    async def test_user_not_found(
        self,
        user_repo: AsyncMock,
        session_repo: AsyncMock,
        hasher: Mock,
    ) -> None:
        user_repo.get_by_id.return_value = Err(AppError.NOT_FOUND)

        uc = ChangePasswordUseCase(
            user_repo=user_repo,
            session_repo=session_repo,
            hasher=hasher,
        )
        inp = ChangePasswordInput(
            user_id=UserId("usr1"),
            current_password="old_pwd",
            new_password="new_pwd_123",
        )
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.NOT_FOUND

    async def test_no_password_hash(
        self,
        user_repo: AsyncMock,
        session_repo: AsyncMock,
        hasher: Mock,
    ) -> None:
        user = _make_user(password_hash=None)
        user_repo.get_by_id.return_value = Ok(user)

        uc = ChangePasswordUseCase(
            user_repo=user_repo,
            session_repo=session_repo,
            hasher=hasher,
        )
        inp = ChangePasswordInput(
            user_id=user.id,
            current_password="old_pwd",
            new_password="new_pwd_123",
        )
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.FORBIDDEN

    async def test_wrong_current_password(
        self,
        user_repo: AsyncMock,
        session_repo: AsyncMock,
        hasher: Mock,
    ) -> None:
        user = _make_user(password_hash="old_hash")
        user_repo.get_by_id.return_value = Ok(user)
        hasher.verify.return_value = False  # current password doesn't match

        uc = ChangePasswordUseCase(
            user_repo=user_repo,
            session_repo=session_repo,
            hasher=hasher,
        )
        inp = ChangePasswordInput(
            user_id=user.id,
            current_password="wrong",
            new_password="new_pwd_123",
        )
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.FORBIDDEN

    async def test_short_new_password(
        self,
        user_repo: AsyncMock,
        session_repo: AsyncMock,
        hasher: Mock,
    ) -> None:
        user = _make_user(password_hash="old_hash")
        user_repo.get_by_id.return_value = Ok(user)
        hasher.verify.return_value = True  # current password matches

        uc = ChangePasswordUseCase(
            user_repo=user_repo,
            session_repo=session_repo,
            hasher=hasher,
        )
        inp = ChangePasswordInput(
            user_id=user.id,
            current_password="old_pwd",
            new_password="short",
        )
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.INVALID_INPUT

    async def test_same_as_old_password(
        self,
        user_repo: AsyncMock,
        session_repo: AsyncMock,
        hasher: Mock,
    ) -> None:
        user = _make_user(password_hash="old_hash")
        user_repo.get_by_id.return_value = Ok(user)
        hasher.verify.side_effect = [True, True]  # current OK, new same as old

        uc = ChangePasswordUseCase(
            user_repo=user_repo,
            session_repo=session_repo,
            hasher=hasher,
        )
        inp = ChangePasswordInput(
            user_id=user.id,
            current_password="old_pwd",
            new_password="same_as_old",
        )
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.INVALID_INPUT

    async def test_repo_save_error(
        self,
        user_repo: AsyncMock,
        session_repo: AsyncMock,
        hasher: Mock,
    ) -> None:
        user = _make_user(password_hash="old_hash")
        user_repo.get_by_id.return_value = Ok(user)
        user_repo.save.return_value = Err(AppError.UNAVAILABLE)
        hasher.verify.side_effect = [True, False]
        hasher.hash.return_value = "new_hash"

        uc = ChangePasswordUseCase(
            user_repo=user_repo,
            session_repo=session_repo,
            hasher=hasher,
        )
        inp = ChangePasswordInput(
            user_id=user.id,
            current_password="old_pwd",
            new_password="new_pwd_123",
        )
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.UNAVAILABLE


# ═══════════════════════════════════════════════════════════════════
# G. ForgotPasswordUseCase
# ═══════════════════════════════════════════════════════════════════


class TestForgotPasswordUseCase:
    """ForgotPasswordUseCase — always returns Ok (no user enumeration)."""

    async def test_success(
        self,
        user_repo: AsyncMock,
        token_store: AsyncMock,
        email_port: AsyncMock,
    ) -> None:
        user = _make_user()
        user_repo.get_by_email.return_value = Ok(user)

        uc = ForgotPasswordUseCase(
            user_repo=user_repo,
            token_store=token_store,
            email_port=email_port,
        )
        inp = ForgotPasswordInput(email="a@b.com")
        result = await uc(inp)

        assert result.is_ok()
        output = result.unwrap()
        assert isinstance(output, ForgotPasswordOutput)
        assert "reset link" in output.message
        token_store.setex.assert_awaited_once()
        email_port.send_verification_code.assert_awaited_once()

    async def test_user_not_found_still_returns_ok(
        self,
        user_repo: AsyncMock,
        token_store: AsyncMock,
        email_port: AsyncMock,
    ) -> None:
        user_repo.get_by_email.return_value = Err(AppError.NOT_FOUND)

        uc = ForgotPasswordUseCase(
            user_repo=user_repo,
            token_store=token_store,
            email_port=email_port,
        )
        inp = ForgotPasswordInput(email="nonexistent@b.com")
        result = await uc(inp)

        assert result.is_ok()
        token_store.setex.assert_not_called()
        email_port.send_verification_code.assert_not_called()

    async def test_email_port_error_still_returns_ok(
        self,
        user_repo: AsyncMock,
        token_store: AsyncMock,
        email_port: AsyncMock,
    ) -> None:
        user = _make_user()
        user_repo.get_by_email.return_value = Ok(user)
        email_port.send_verification_code.side_effect = RuntimeError("SMTP down")

        uc = ForgotPasswordUseCase(
            user_repo=user_repo,
            token_store=token_store,
            email_port=email_port,
        )
        inp = ForgotPasswordInput(email="a@b.com")
        result = await uc(inp)

        assert result.is_ok()
        token_store.setex.assert_awaited_once()
