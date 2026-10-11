"""Comprehensive unit tests for auth use cases batch 2.

Covers:
  - Setup2faUseCase
  - Verify2faLoginUseCase
  - LogoutUseCase
  - ResolveIdentityUseCase
  - VerifyAndMergeUseCase
  - LinkIdentityUseCase
"""

from __future__ import annotations

from unittest.mock import AsyncMock, Mock, patch

import pytest

from application.use_cases.auth.link_identity_use_case import (
    LinkIdentityInput,
    LinkIdentityOutput,
    LinkIdentityUseCase,
)
from application.use_cases.auth.logout_use_case import (
    LogoutInput,
    LogoutOutput,
    LogoutUseCase,
)
from application.use_cases.auth.resolve_identity_use_case import (
    ResolveIdentityInput,
    ResolveIdentityOutput,
    ResolveIdentityUseCase,
)
from application.use_cases.auth.setup_2fa_use_case import (
    Setup2faInput,
    Setup2faOutput,
    Setup2faUseCase,
)
from application.use_cases.auth.verify_2fa_login_use_case import (
    Verify2faLoginInput,
    Verify2faLoginOutput,
    Verify2faLoginUseCase,
)
from application.use_cases.auth.verify_and_merge_use_case import (
    VerifyAndMergeInput,
    VerifyAndMergeOutput,
    VerifyAndMergeUseCase,
)
from domain.entities.recovery_code import RecoveryCode
from domain.entities.user import User
from domain.entities.user_identity import UserIdentity
from domain.entities.user_session import UserSession
from domain.entities.user_totp import UserTotp
from domain.value_objects.user_status import UserStatus
from shared.errors import AppError
from shared.ids import (
    IdentityId,
    RecoveryCodeId,
    SessionId,
    TenantId,
    UserId,
)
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
    password_hash: str | None = None,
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


def _make_session(
    session_id: str = "sess1",
    user_id: str = "usr1",
    tenant_id: str = "t1",
    revoked: bool = False,
) -> UserSession:
    now = utc_now()
    return UserSession(
        id=SessionId(session_id),
        user_id=UserId(user_id),
        tenant_id=TenantId(tenant_id),
        refresh_token_hash="hash",
        issued_at=now,
        expires_at=now,
        revoked_at=now if revoked else None,
    )


def _make_identity(
    identity_id: str = "id1",
    user_id: str = "usr1",
    provider: str = "telegram",
    provider_identity: str = "12345",
    tenant_id: str = "t1",
) -> UserIdentity:
    return UserIdentity(
        id=IdentityId(identity_id),
        user_id=UserId(user_id),
        provider=provider,
        provider_identity=provider_identity,
        tenant_id=TenantId(tenant_id),
    )


# ═══════════════════════════════════════════════════════════════════
# Shared fixtures
# ═══════════════════════════════════════════════════════════════════


@pytest.fixture
def user_repo() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def identity_repo() -> AsyncMock:
    return AsyncMock()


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
def token_store() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def hasher() -> Mock:
    m = Mock()
    m.hash.return_value = "hashed_value"
    m.verify.return_value = False
    m.generate_token.return_value = "random_token_hex"
    return m


@pytest.fixture
def encryptor() -> Mock:
    m = Mock()
    m.encrypt.return_value = "encrypted_secret"
    m.decrypt.return_value = "plaintext_secret"
    return m


@pytest.fixture
def jwt_port() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def token_blacklist() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def issue_session_uc() -> AsyncMock:
    uc = AsyncMock()
    session = _make_session()
    from application.use_cases.auth.issue_session_use_case import IssueSessionOutput

    uc.return_value = Ok(
        IssueSessionOutput(
            session=session,
            access_token="access_jwt",
            refresh_token="refresh_jwt",
            expires_in=3600,
        )
    )
    return uc


# ═══════════════════════════════════════════════════════════════════
# A. Setup2faUseCase
# ═══════════════════════════════════════════════════════════════════


class TestSetup2faUseCase:
    """Setup2faUseCase — generate TOTP secret and recovery codes."""

    async def test_success(
        self,
        user_repo: AsyncMock,
        totp_repo: AsyncMock,
        recovery_code_repo: AsyncMock,
        hasher: Mock,
        encryptor: Mock,
    ) -> None:
        user = _make_user()
        user_repo.get_by_id.return_value = Ok(user)
        totp_repo.get_by_user_id.return_value = Ok(None)
        totp_repo.save.return_value = Ok(None)
        recovery_code_repo.delete_all_for_user.return_value = Ok(None)
        recovery_code_repo.create_many.return_value = Ok(None)
        hasher.hash.return_value = "rc_hash"

        mock_pyotp = Mock()
        mock_pyotp.random_base32.return_value = "BASE32SECRET"
        mock_totp = Mock()
        mock_totp.provisioning_uri.return_value = "otpauth://totp/Bayan:test?secret=BASE32SECRET"
        mock_pyotp.TOTP.return_value = mock_totp

        with patch.dict("sys.modules", {"pyotp": mock_pyotp}):
            uc = Setup2faUseCase(
                totp_repo=totp_repo,
                recovery_code_repo=recovery_code_repo,
                user_repo=user_repo,
                hasher=hasher,
                encryptor=encryptor,
            )
            inp = Setup2faInput(user_id=user.id)
            result = await uc(inp)

        assert result.is_ok()
        output = result.unwrap()
        assert isinstance(output, Setup2faOutput)
        assert output.provisioning_uri.startswith("otpauth://")
        assert len(output.recovery_codes) == 10
        totp_repo.save.assert_awaited_once()
        recovery_code_repo.create_many.assert_awaited_once()

    async def test_user_not_found(
        self,
        user_repo: AsyncMock,
        totp_repo: AsyncMock,
        recovery_code_repo: AsyncMock,
        hasher: Mock,
        encryptor: Mock,
    ) -> None:
        user_repo.get_by_id.return_value = Err(AppError.NOT_FOUND)

        mock_pyotp = Mock()
        with patch.dict("sys.modules", {"pyotp": mock_pyotp}):
            uc = Setup2faUseCase(
                totp_repo=totp_repo,
                recovery_code_repo=recovery_code_repo,
                user_repo=user_repo,
                hasher=hasher,
                encryptor=encryptor,
            )
            inp = Setup2faInput(user_id=UserId("usr1"))
            result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.NOT_FOUND

    async def test_already_setup(
        self,
        user_repo: AsyncMock,
        totp_repo: AsyncMock,
        recovery_code_repo: AsyncMock,
        hasher: Mock,
        encryptor: Mock,
    ) -> None:
        user = _make_user()
        user_repo.get_by_id.return_value = Ok(user)

        existing_totp = UserTotp(user_id=user.id, secret_encrypted="enc", enabled=True)
        totp_repo.get_by_user_id.return_value = Ok(existing_totp)

        mock_pyotp = Mock()
        with patch.dict("sys.modules", {"pyotp": mock_pyotp}):
            uc = Setup2faUseCase(
                totp_repo=totp_repo,
                recovery_code_repo=recovery_code_repo,
                user_repo=user_repo,
                hasher=hasher,
                encryptor=encryptor,
            )
            inp = Setup2faInput(user_id=user.id)
            result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.CONFLICT

    async def test_repo_error(
        self,
        user_repo: AsyncMock,
        totp_repo: AsyncMock,
        recovery_code_repo: AsyncMock,
        hasher: Mock,
        encryptor: Mock,
    ) -> None:
        user = _make_user()
        user_repo.get_by_id.return_value = Ok(user)
        totp_repo.get_by_user_id.return_value = Ok(None)
        totp_repo.save.return_value = Err(AppError.UNAVAILABLE)

        mock_pyotp = Mock()
        mock_pyotp.random_base32.return_value = "BASE32SECRET"
        mock_totp = Mock()
        mock_totp.provisioning_uri.return_value = "otpauth://totp/Bayan:test?secret=BASE32SECRET"
        mock_pyotp.TOTP.return_value = mock_totp

        with patch.dict("sys.modules", {"pyotp": mock_pyotp}):
            uc = Setup2faUseCase(
                totp_repo=totp_repo,
                recovery_code_repo=recovery_code_repo,
                user_repo=user_repo,
                hasher=hasher,
                encryptor=encryptor,
            )
            inp = Setup2faInput(user_id=user.id)
            result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.UNAVAILABLE


# ═══════════════════════════════════════════════════════════════════
# B. Verify2faLoginUseCase
# ═══════════════════════════════════════════════════════════════════


class TestVerify2faLoginUseCase:
    """Verify2faLoginUseCase — verify TOTP or recovery code during login."""

    async def test_success(
        self,
        totp_repo: AsyncMock,
        recovery_code_repo: AsyncMock,
        issue_session_uc: AsyncMock,
        hasher: Mock,
        encryptor: Mock,
    ) -> None:
        user_id = UserId("usr1")
        totp = UserTotp(user_id=user_id, secret_encrypted="enc", enabled=True)
        totp_repo.get_by_user_id.return_value = Ok(totp)
        encryptor.decrypt.return_value = "plaintext_secret"

        mock_pyotp = Mock()
        mock_totp = Mock()
        mock_totp.verify.return_value = True
        mock_pyotp.TOTP.return_value = mock_totp

        with patch.dict("sys.modules", {"pyotp": mock_pyotp}):
            uc = Verify2faLoginUseCase(
                totp_repo=totp_repo,
                recovery_code_repo=recovery_code_repo,
                issue_session_use_case=issue_session_uc,
                hasher=hasher,
                encryptor=encryptor,
            )
            inp = Verify2faLoginInput(user_id=user_id, code="123456")
            result = await uc(inp)

        assert result.is_ok()
        output = result.unwrap()
        assert isinstance(output, Verify2faLoginOutput)
        assert output.user_id == user_id
        assert output.access_token == "access_jwt"
        issue_session_uc.assert_awaited_once()

    async def test_invalid_totp_code(
        self,
        totp_repo: AsyncMock,
        recovery_code_repo: AsyncMock,
        issue_session_uc: AsyncMock,
        hasher: Mock,
        encryptor: Mock,
    ) -> None:
        user_id = UserId("usr1")
        totp = UserTotp(user_id=user_id, secret_encrypted="enc", enabled=True)
        totp_repo.get_by_user_id.return_value = Ok(totp)
        encryptor.decrypt.return_value = "plaintext_secret"

        mock_pyotp = Mock()
        mock_totp = Mock()
        mock_totp.verify.return_value = False
        mock_pyotp.TOTP.return_value = mock_totp

        recovery_code_repo.get_unused_by_user_id.return_value = Ok([])

        with patch.dict("sys.modules", {"pyotp": mock_pyotp}):
            uc = Verify2faLoginUseCase(
                totp_repo=totp_repo,
                recovery_code_repo=recovery_code_repo,
                issue_session_use_case=issue_session_uc,
                hasher=hasher,
                encryptor=encryptor,
            )
            inp = Verify2faLoginInput(user_id=user_id, code="000000")
            result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.VERIFICATION_CODE_INVALID

    async def test_session_not_found(
        self,
        totp_repo: AsyncMock,
        recovery_code_repo: AsyncMock,
        issue_session_uc: AsyncMock,
        hasher: Mock,
        encryptor: Mock,
    ) -> None:
        user_id = UserId("usr1")
        totp = UserTotp(user_id=user_id, secret_encrypted="enc", enabled=True)
        totp_repo.get_by_user_id.return_value = Ok(totp)
        encryptor.decrypt.return_value = "plaintext_secret"

        mock_pyotp = Mock()
        mock_totp = Mock()
        mock_totp.verify.return_value = True
        mock_pyotp.TOTP.return_value = mock_totp

        issue_session_uc.return_value = Err(AppError.UNAVAILABLE)

        with patch.dict("sys.modules", {"pyotp": mock_pyotp}):
            uc = Verify2faLoginUseCase(
                totp_repo=totp_repo,
                recovery_code_repo=recovery_code_repo,
                issue_session_use_case=issue_session_uc,
                hasher=hasher,
                encryptor=encryptor,
            )
            inp = Verify2faLoginInput(user_id=user_id, code="123456")
            result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.UNAVAILABLE

    async def test_user_not_found(
        self,
        totp_repo: AsyncMock,
        recovery_code_repo: AsyncMock,
        issue_session_uc: AsyncMock,
        hasher: Mock,
        encryptor: Mock,
    ) -> None:
        user_id = UserId("usr1")
        totp_repo.get_by_user_id.return_value = Err(AppError.NOT_FOUND)

        mock_pyotp = Mock()
        with patch.dict("sys.modules", {"pyotp": mock_pyotp}):
            uc = Verify2faLoginUseCase(
                totp_repo=totp_repo,
                recovery_code_repo=recovery_code_repo,
                issue_session_use_case=issue_session_uc,
                hasher=hasher,
                encryptor=encryptor,
            )
            inp = Verify2faLoginInput(user_id=user_id, code="123456")
            result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.NOT_FOUND


# ═══════════════════════════════════════════════════════════════════
# C. LogoutUseCase
# ═══════════════════════════════════════════════════════════════════


class TestLogoutUseCase:
    """LogoutUseCase — revoke a session and optionally blacklist access token."""

    async def test_success(
        self,
        session_repo: AsyncMock,
        jwt_port: AsyncMock,
        token_blacklist: AsyncMock,
    ) -> None:
        claims = Mock()
        claims.sid = "sess1"
        jwt_port.verify_refresh_token.return_value = claims

        session = _make_session(revoked=False)
        session_repo.get_by_id.return_value = Ok(session)
        session_repo.save.return_value = Ok(None)

        uc = LogoutUseCase(
            session_repo=session_repo,
            jwt_port=jwt_port,
            token_blacklist=token_blacklist,
        )
        inp = LogoutInput(refresh_token="some.jwt.token")
        result = await uc(inp)

        assert result.is_ok()
        output = result.unwrap()
        assert isinstance(output, LogoutOutput)
        assert output.was_revoked is True
        session_repo.save.assert_awaited_once()

    async def test_session_not_found(
        self,
        session_repo: AsyncMock,
        jwt_port: AsyncMock,
        token_blacklist: AsyncMock,
    ) -> None:
        claims = Mock()
        claims.sid = "sess1"
        jwt_port.verify_refresh_token.return_value = claims

        session_repo.get_by_id.return_value = Err(AppError.NOT_FOUND)

        uc = LogoutUseCase(
            session_repo=session_repo,
            jwt_port=jwt_port,
            token_blacklist=token_blacklist,
        )
        inp = LogoutInput(refresh_token="some.jwt.token")
        result = await uc(inp)

        assert result.is_ok()
        output = result.unwrap()
        assert output.was_revoked is False

    async def test_repo_error(
        self,
        session_repo: AsyncMock,
        jwt_port: AsyncMock,
        token_blacklist: AsyncMock,
    ) -> None:
        claims = Mock()
        claims.sid = "sess1"
        jwt_port.verify_refresh_token.return_value = claims

        session = _make_session(revoked=False)
        session_repo.get_by_id.return_value = Ok(session)
        session_repo.save.return_value = Err(AppError.UNAVAILABLE)

        uc = LogoutUseCase(
            session_repo=session_repo,
            jwt_port=jwt_port,
            token_blacklist=token_blacklist,
        )
        inp = LogoutInput(refresh_token="some.jwt.token")
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.UNAVAILABLE

    async def test_fallback_revokes_all_sessions_without_refresh_token(
        self,
        session_repo: AsyncMock,
        jwt_port: AsyncMock,
        token_blacklist: AsyncMock,
    ) -> None:
        """R6: cookie-mode logout with no refresh token revokes all user sessions."""
        session_repo.revoke_all_for_user.return_value = Ok(2)

        uc = LogoutUseCase(
            session_repo=session_repo,
            jwt_port=jwt_port,
            token_blacklist=token_blacklist,
        )
        result = await uc(LogoutInput(user_id=UserId("usr1")))

        assert result.is_ok()
        assert result.unwrap().was_revoked is True
        session_repo.revoke_all_for_user.assert_awaited_once_with(UserId("usr1"))
        jwt_port.verify_refresh_token.assert_not_awaited()

    async def test_fallback_revokes_none_when_user_has_no_sessions(
        self,
        session_repo: AsyncMock,
        jwt_port: AsyncMock,
        token_blacklist: AsyncMock,
    ) -> None:
        """R6: zero active sessions for the user → was_revoked=False."""
        session_repo.revoke_all_for_user.return_value = Ok(0)

        uc = LogoutUseCase(
            session_repo=session_repo,
            jwt_port=jwt_port,
            token_blacklist=token_blacklist,
        )
        result = await uc(LogoutInput(user_id=UserId("usr1")))

        assert result.is_ok()
        assert result.unwrap().was_revoked is False

    async def test_no_refresh_no_user_returns_not_revoked(
        self,
        session_repo: AsyncMock,
        jwt_port: AsyncMock,
        token_blacklist: AsyncMock,
    ) -> None:
        """R6: nothing to revoke when neither a refresh token nor a user is given."""
        uc = LogoutUseCase(
            session_repo=session_repo,
            jwt_port=jwt_port,
            token_blacklist=token_blacklist,
        )
        result = await uc(LogoutInput())

        assert result.is_ok()
        assert result.unwrap().was_revoked is False
        session_repo.revoke_all_for_user.assert_not_awaited()
        jwt_port.verify_refresh_token.assert_not_awaited()

    async def test_fallback_revocation_error_propagates(
        self,
        session_repo: AsyncMock,
        jwt_port: AsyncMock,
        token_blacklist: AsyncMock,
    ) -> None:
        """R6: a storage failure on the fallback path surfaces as an Err."""
        session_repo.revoke_all_for_user.return_value = Err(AppError.UNAVAILABLE)

        uc = LogoutUseCase(
            session_repo=session_repo,
            jwt_port=jwt_port,
            token_blacklist=token_blacklist,
        )
        result = await uc(LogoutInput(user_id=UserId("usr1")))

        assert result.is_err()
        assert result.error is AppError.UNAVAILABLE

    async def test_access_token_blacklisted_without_refresh_token(
        self,
        session_repo: AsyncMock,
        jwt_port: AsyncMock,
        token_blacklist: AsyncMock,
    ) -> None:
        """H-001 + R6: the access JWT is blacklisted even when the refresh"
        " token is missing (cookie-mode logout fallback)."""
        access_claims = Mock()
        access_claims.jti = "jti-abc"
        access_claims.exp = int(__import__("time").time()) + 600
        jwt_port.verify_access_token.return_value = access_claims
        session_repo.revoke_all_for_user.return_value = Ok(1)

        uc = LogoutUseCase(
            session_repo=session_repo,
            jwt_port=jwt_port,
            token_blacklist=token_blacklist,
        )
        result = await uc(LogoutInput(access_token="access.jwt.token", user_id=UserId("usr1")))

        assert result.is_ok()
        assert result.unwrap().was_revoked is True
        token_blacklist.setex.assert_awaited_once()
        key, value, ttl = token_blacklist.setex.await_args.args
        assert key == "blacklist:jti-abc"
        assert value == "1"
        assert 600 <= ttl <= 601
        session_repo.revoke_all_for_user.assert_awaited_once_with(UserId("usr1"))

    async def test_access_token_blacklisted_when_session_revocation_fails(
        self,
        session_repo: AsyncMock,
        jwt_port: AsyncMock,
        token_blacklist: AsyncMock,
    ) -> None:
        """H-001: blacklisting still happens when the refresh-token session"
        " cannot be resolved (e.g. invalid refresh token)."""
        access_claims = Mock()
        access_claims.jti = "jti-xyz"
        access_claims.exp = int(__import__("time").time()) + 300
        jwt_port.verify_access_token.return_value = access_claims
        jwt_port.verify_refresh_token.side_effect = Exception("expired")

        uc = LogoutUseCase(
            session_repo=session_repo,
            jwt_port=jwt_port,
            token_blacklist=token_blacklist,
        )
        result = await uc(LogoutInput(refresh_token="expired.refresh", access_token="access.jwt.token"))

        assert result.is_ok()
        assert result.unwrap().was_revoked is False
        token_blacklist.setex.assert_awaited_once()
        key, value, ttl = token_blacklist.setex.await_args.args
        assert key == "blacklist:jti-xyz"
        assert value == "1"
        assert 300 <= ttl <= 301


# ═══════════════════════════════════════════════════════════════════
# D. ResolveIdentityUseCase
# ═══════════════════════════════════════════════════════════════════


class TestResolveIdentityUseCase:
    """ResolveIdentityUseCase — resolve provider identity to central UserId."""

    async def test_success(
        self,
        user_repo: AsyncMock,
        identity_repo: AsyncMock,
    ) -> None:
        identity = _make_identity(user_id="usr1")
        identity_repo.get_by_provider.return_value = Ok(identity)

        uc = ResolveIdentityUseCase(
            user_repo=user_repo,
            identity_repo=identity_repo,
        )
        inp = ResolveIdentityInput(provider="telegram", provider_identity="12345")
        result = await uc(inp)

        assert result.is_ok()
        output = result.unwrap()
        assert isinstance(output, ResolveIdentityOutput)
        assert output.user_id == identity.user_id
        assert output.is_new_user is False

    async def test_identity_not_found(
        self,
        user_repo: AsyncMock,
        identity_repo: AsyncMock,
    ) -> None:
        identity_repo.get_by_provider.return_value = Err(AppError.NOT_FOUND)
        user_repo.save.return_value = Ok(None)
        identity_repo.save.return_value = Ok(None)

        uc = ResolveIdentityUseCase(
            user_repo=user_repo,
            identity_repo=identity_repo,
        )
        inp = ResolveIdentityInput(
            provider="telegram",
            provider_identity="99999",
            display_name="New User",
        )
        result = await uc(inp)

        assert result.is_ok()
        output = result.unwrap()
        assert output.is_new_user is True
        user_repo.save.assert_awaited_once()
        identity_repo.save.assert_awaited_once()


# ═══════════════════════════════════════════════════════════════════
# E. VerifyAndMergeUseCase
# ═══════════════════════════════════════════════════════════════════


class TestVerifyAndMergeUseCase:
    """VerifyAndMergeUseCase — verify merge code and complete identity merge."""

    async def test_success(
        self,
        token_store: AsyncMock,
        identity_repo: AsyncMock,
    ) -> None:
        import json

        token_store.get.return_value = json.dumps({"code": "valid123"})
        identity_repo.get_by_provider.return_value = Err(AppError.NOT_FOUND)
        identity_repo.save.return_value = Ok(None)

        uc = VerifyAndMergeUseCase(
            token_store=token_store,
            identity_repo=identity_repo,
        )
        inp = VerifyAndMergeInput(
            source_user_id=UserId("usr1"),
            target_provider="telegram",
            target_provider_identity="12345",
            code="valid123",
        )
        result = await uc(inp)

        assert result.is_ok()
        output = result.unwrap()
        assert isinstance(output, VerifyAndMergeOutput)
        assert isinstance(output.identity, UserIdentity)
        assert output.identity.user_id == UserId("usr1")
        token_store.delete.assert_awaited_once()

    async def test_merge_conflict(
        self,
        token_store: AsyncMock,
        identity_repo: AsyncMock,
    ) -> None:
        import json

        token_store.get.return_value = json.dumps({"code": "valid123"})

        existing_identity = _make_identity(user_id="other_user")
        identity_repo.get_by_provider.return_value = Ok(existing_identity)

        uc = VerifyAndMergeUseCase(
            token_store=token_store,
            identity_repo=identity_repo,
        )
        inp = VerifyAndMergeInput(
            source_user_id=UserId("usr1"),
            target_provider="telegram",
            target_provider_identity="12345",
            code="valid123",
        )
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.IDENTITY_CONFLICT

    async def test_repo_error(
        self,
        token_store: AsyncMock,
        identity_repo: AsyncMock,
    ) -> None:
        import json

        token_store.get.return_value = json.dumps({"code": "valid123"})
        identity_repo.get_by_provider.return_value = Err(AppError.UNAVAILABLE)

        uc = VerifyAndMergeUseCase(
            token_store=token_store,
            identity_repo=identity_repo,
        )
        inp = VerifyAndMergeInput(
            source_user_id=UserId("usr1"),
            target_provider="telegram",
            target_provider_identity="12345",
            code="valid123",
        )
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.UNAVAILABLE


# ═══════════════════════════════════════════════════════════════════
# F. LinkIdentityUseCase
# ═══════════════════════════════════════════════════════════════════


class TestLinkIdentityUseCase:
    """LinkIdentityUseCase — link provider identity to central User."""

    async def test_success(
        self,
        identity_repo: AsyncMock,
    ) -> None:
        identity_repo.get_by_provider.return_value = Err(AppError.NOT_FOUND)
        identity_repo.save.return_value = Ok(None)

        uc = LinkIdentityUseCase(identity_repo=identity_repo)
        inp = LinkIdentityInput(
            user_id=UserId("usr1"),
            provider="telegram",
            provider_identity="12345",
        )
        result = await uc(inp)

        assert result.is_ok()
        output = result.unwrap()
        assert isinstance(output, LinkIdentityOutput)
        assert output.was_replaced is False
        identity_repo.save.assert_awaited_once()

    async def test_identity_already_linked_to_same_user(
        self,
        identity_repo: AsyncMock,
    ) -> None:
        identity = _make_identity(user_id="usr1")
        identity_repo.get_by_provider.return_value = Ok(identity)

        uc = LinkIdentityUseCase(identity_repo=identity_repo)
        inp = LinkIdentityInput(
            user_id=UserId("usr1"),
            provider="telegram",
            provider_identity="12345",
        )
        result = await uc(inp)

        assert result.is_ok()
        output = result.unwrap()
        assert output.was_replaced is False
        identity_repo.save.assert_not_called()

    async def test_repo_save_error(
        self,
        identity_repo: AsyncMock,
    ) -> None:
        identity_repo.get_by_provider.return_value = Err(AppError.NOT_FOUND)
        identity_repo.save.return_value = Err(AppError.UNAVAILABLE)

        uc = LinkIdentityUseCase(identity_repo=identity_repo)
        inp = LinkIdentityInput(
            user_id=UserId("usr1"),
            provider="telegram",
            provider_identity="12345",
        )
        result = await uc(inp)

        assert result.is_err()
        assert result.error is AppError.UNAVAILABLE
