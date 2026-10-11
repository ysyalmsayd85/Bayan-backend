"""Tests for LoginWithPasswordUseCase — Phase 1.1 password auth."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from application.use_cases.auth.issue_session_use_case import (
    IssueSessionOutput,
)
from application.use_cases.auth.login_with_password_use_case import (
    LoginWithPasswordInput,
    LoginWithPasswordOutput,
    LoginWithPasswordUseCase,
)
from domain.entities.user import User
from domain.entities.user_totp import UserTotp
from domain.value_objects.user_status import UserStatus
from infrastructure.adapters.argon2_hasher import Argon2Hasher
from shared.errors import AppError
from shared.ids import UserId, mk_tenant_id, mk_user_id
from shared.result import Err, Ok


def _make_verified_user(
    user_id: UserId | None = None,
    password_hash: str | None = "$argon2id$v=19$m=65536,t=3,p=4$correcthash",
) -> User:
    return User(
        tenant_id=mk_tenant_id(),
        id=user_id or mk_user_id(),
        display_name="Test User",
        email="test@example.com",
        email_verified=True,
        password_hash=password_hash,
        status=UserStatus.ACTIVE,
    )


def _make_unverified_user(
    password_hash: str = "$argon2id$v=19$m=65536,t=3,p=4$correcthash",
) -> User:
    return User(
        tenant_id=mk_tenant_id(),
        id=mk_user_id(),
        display_name="Unverified User",
        email="unverified@example.com",
        email_verified=False,
        password_hash=password_hash,
        status=UserStatus.UNVERIFIED,
    )


class TestLoginWithPasswordUseCase:
    @pytest.fixture
    def mock_user_repo(self) -> AsyncMock:
        repo = AsyncMock()
        repo.get_by_email.return_value = Ok(_make_verified_user())
        return repo

    @pytest.fixture
    def mock_hasher(self) -> MagicMock:
        hasher = MagicMock(spec=Argon2Hasher)
        hasher.verify.return_value = True
        hasher.generate_token.return_value = "raw_refresh_token"
        hasher.hash.return_value = "hashed_refresh_token"
        return hasher

    @pytest.fixture
    def mock_issue_session(self) -> AsyncMock:
        uc = AsyncMock()
        mock_session = MagicMock()
        mock_session.tenant_id = "tenant_123"
        uc.return_value = Ok(
            IssueSessionOutput(
                session=mock_session,
                access_token="jwt_access_token",
                refresh_token="raw_refresh_token",
                expires_in=900,
            )
        )
        return uc

    @pytest.fixture
    def mock_login_event_repo(self) -> AsyncMock:
        repo = AsyncMock()
        repo.create.return_value = Ok(None)
        return repo

    @pytest.fixture
    def use_case(
        self,
        mock_user_repo: AsyncMock,
        mock_hasher: MagicMock,
        mock_issue_session: AsyncMock,
        mock_login_event_repo: AsyncMock,
    ) -> LoginWithPasswordUseCase:
        return LoginWithPasswordUseCase(
            user_repo=mock_user_repo,
            hasher=mock_hasher,
            issue_session_use_case=mock_issue_session,
            login_event_repo=mock_login_event_repo,
        )

    async def test_successful_login(
        self,
        use_case: LoginWithPasswordUseCase,
        mock_hasher: MagicMock,
        mock_issue_session: AsyncMock,
        mock_login_event_repo: AsyncMock,
    ) -> None:
        result = await use_case(
            LoginWithPasswordInput(
                email="test@example.com",
                password="correctpassword",
            )
        )
        assert result.is_ok()
        output: LoginWithPasswordOutput = result.unwrap()
        assert output.access_token == "jwt_access_token"
        assert output.refresh_token == "raw_refresh_token"
        assert output.is_new_user is False
        mock_hasher.verify.assert_called_once()
        mock_issue_session.assert_awaited_once()
        login_event_call = mock_login_event_repo.create.call_args[0][0]
        assert login_event_call.success is True

    async def test_login_unknown_email_returns_generic_error(
        self,
        use_case: LoginWithPasswordUseCase,
        mock_user_repo: AsyncMock,
        mock_login_event_repo: AsyncMock,
    ) -> None:
        mock_user_repo.get_by_email.return_value = Err(AppError.NOT_FOUND)
        result = await use_case(
            LoginWithPasswordInput(
                email="unknown@example.com",
                password="anypassword",
            )
        )
        assert result.is_err()
        assert result.error is AppError.UNAUTHENTICATED
        login_event_call = mock_login_event_repo.create.call_args[0][0]
        assert login_event_call.success is False
        assert "Invalid credentials" in login_event_call.failure_reason

    async def test_login_wrong_password_returns_generic_error(
        self,
        use_case: LoginWithPasswordUseCase,
        mock_hasher: MagicMock,
        mock_login_event_repo: AsyncMock,
    ) -> None:
        mock_hasher.verify.return_value = False
        result = await use_case(
            LoginWithPasswordInput(
                email="test@example.com",
                password="wrongpassword",
            )
        )
        assert result.is_err()
        assert result.error is AppError.UNAUTHENTICATED
        login_event_call = mock_login_event_repo.create.call_args[0][0]
        assert login_event_call.success is False

    async def test_login_before_verification_returns_verification_required(
        self,
        use_case: LoginWithPasswordUseCase,
        mock_user_repo: AsyncMock,
        mock_login_event_repo: AsyncMock,
    ) -> None:
        mock_user_repo.get_by_email.return_value = Ok(_make_unverified_user())
        result = await use_case(
            LoginWithPasswordInput(
                email="unverified@example.com",
                password="anypassword",
            )
        )
        assert result.is_err()
        assert result.error is AppError.VERIFICATION_REQUIRED
        login_event_call = mock_login_event_repo.create.call_args[0][0]
        assert login_event_call.success is False

    async def test_login_with_no_password_hash_returns_generic_error(
        self,
        use_case: LoginWithPasswordUseCase,
        mock_user_repo: AsyncMock,
        mock_login_event_repo: AsyncMock,
    ) -> None:
        user = _make_verified_user(password_hash=None)
        mock_user_repo.get_by_email.return_value = Ok(user)
        result = await use_case(
            LoginWithPasswordInput(
                email="test@example.com",
                password="anypassword",
            )
        )
        assert result.is_err()
        assert result.error is AppError.UNAUTHENTICATED

    async def test_email_is_lowered(
        self,
        use_case: LoginWithPasswordUseCase,
        mock_user_repo: AsyncMock,
    ) -> None:
        result = await use_case(
            LoginWithPasswordInput(
                email="  Test@Example.COM  ",
                password="correctpassword",
            )
        )
        assert result.is_ok()
        mock_user_repo.get_by_email.assert_called_once_with("test@example.com")

    async def test_issue_session_failure_propagates(
        self,
        use_case: LoginWithPasswordUseCase,
        mock_issue_session: AsyncMock,
        mock_login_event_repo: AsyncMock,
    ) -> None:
        mock_issue_session.return_value = Err(AppError.UNAVAILABLE)
        result = await use_case(
            LoginWithPasswordInput(
                email="test@example.com",
                password="correctpassword",
            )
        )
        assert result.is_err()
        assert result.error is AppError.UNAVAILABLE
        login_event_call = mock_login_event_repo.create.call_args[0][0]
        assert login_event_call.success is False


class TestLogin2faChallenge:
    """F-02 regression — 2FA must be enforced at login (C-001).

    When ``totp_repo``/``jwt_port`` are wired (as they now are in
    ``bootstrap_auth``) a user with TOTP enabled must receive a challenge
    token — and NO access/refresh tokens — instead of a session.
    """

    @pytest.fixture
    def mock_user_repo(self) -> AsyncMock:
        repo = AsyncMock()
        repo.get_by_email.return_value = Ok(_make_verified_user())
        return repo

    @pytest.fixture
    def mock_hasher(self) -> MagicMock:
        hasher = MagicMock(spec=Argon2Hasher)
        hasher.verify.return_value = True
        return hasher

    @pytest.fixture
    def mock_issue_session(self) -> AsyncMock:
        uc = AsyncMock()
        mock_session = MagicMock()
        mock_session.tenant_id = "tenant_123"
        uc.return_value = Ok(
            IssueSessionOutput(
                session=mock_session,
                access_token="jwt_access_token",
                refresh_token="raw_refresh_token",
                expires_in=900,
            )
        )
        return uc

    @pytest.fixture
    def mock_login_event_repo(self) -> AsyncMock:
        repo = AsyncMock()
        repo.create.return_value = Ok(None)
        return repo

    async def test_2fa_enabled_returns_challenge_and_no_session(
        self,
        mock_user_repo: AsyncMock,
        mock_hasher: MagicMock,
        mock_issue_session: AsyncMock,
        mock_login_event_repo: AsyncMock,
    ) -> None:
        totp_repo = AsyncMock()
        totp_repo.get_by_user_id.return_value = Ok(
            UserTotp(user_id=mk_user_id(), secret_encrypted="encrypted", enabled=True)
        )
        jwt_port = AsyncMock()
        jwt_port.sign_challenge_token.return_value = "challenge_token_abc"

        uc = LoginWithPasswordUseCase(
            user_repo=mock_user_repo,
            hasher=mock_hasher,
            issue_session_use_case=mock_issue_session,
            login_event_repo=mock_login_event_repo,
            totp_repo=totp_repo,
            jwt_port=jwt_port,
        )
        result = await uc(
            LoginWithPasswordInput(
                email="test@example.com",
                password="correctpassword",
            )
        )
        assert result.is_ok()
        output: LoginWithPasswordOutput = result.unwrap()
        assert output.requires_2fa is True
        assert output.challenge_token == "challenge_token_abc"
        assert output.access_token == ""
        assert output.refresh_token == ""
        mock_issue_session.assert_not_awaited()
        jwt_port.sign_challenge_token.assert_awaited_once_with(
            mock_user_repo.get_by_email.return_value.unwrap().id,
            device=None,
        )

    async def test_totp_row_missing_issues_normal_session(
        self,
        mock_user_repo: AsyncMock,
        mock_hasher: MagicMock,
        mock_issue_session: AsyncMock,
        mock_login_event_repo: AsyncMock,
    ) -> None:
        totp_repo = AsyncMock()
        totp_repo.get_by_user_id.return_value = Ok(None)
        jwt_port = AsyncMock()

        uc = LoginWithPasswordUseCase(
            user_repo=mock_user_repo,
            hasher=mock_hasher,
            issue_session_use_case=mock_issue_session,
            login_event_repo=mock_login_event_repo,
            totp_repo=totp_repo,
            jwt_port=jwt_port,
        )
        result = await uc(
            LoginWithPasswordInput(
                email="test@example.com",
                password="correctpassword",
            )
        )
        assert result.is_ok()
        output: LoginWithPasswordOutput = result.unwrap()
        assert output.requires_2fa is False
        assert output.access_token == "jwt_access_token"
        mock_issue_session.assert_awaited_once()

    async def test_totp_disabled_issues_normal_session(
        self,
        mock_user_repo: AsyncMock,
        mock_hasher: MagicMock,
        mock_issue_session: AsyncMock,
        mock_login_event_repo: AsyncMock,
    ) -> None:
        totp_repo = AsyncMock()
        totp_repo.get_by_user_id.return_value = Ok(
            UserTotp(user_id=mk_user_id(), secret_encrypted="encrypted", enabled=False)
        )
        jwt_port = AsyncMock()

        uc = LoginWithPasswordUseCase(
            user_repo=mock_user_repo,
            hasher=mock_hasher,
            issue_session_use_case=mock_issue_session,
            login_event_repo=mock_login_event_repo,
            totp_repo=totp_repo,
            jwt_port=jwt_port,
        )
        result = await uc(
            LoginWithPasswordInput(
                email="test@example.com",
                password="correctpassword",
            )
        )
        assert result.is_ok()
        output: LoginWithPasswordOutput = result.unwrap()
        assert output.requires_2fa is False
        assert output.access_token == "jwt_access_token"
        jwt_port.sign_challenge_token.assert_not_awaited()
