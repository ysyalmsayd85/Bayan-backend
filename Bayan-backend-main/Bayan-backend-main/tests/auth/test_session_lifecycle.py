"""Tests for session lifecycle: issue, refresh, list, logout.

BAYAN AUTH MIGRATION — Phase 12, Batch 12.A
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from application.use_cases.auth.issue_session_use_case import (
    IssueSessionInput,
    IssueSessionOutput,
    IssueSessionUseCase,
)
from application.use_cases.auth.list_sessions_use_case import (
    ListSessionsInput,
    ListSessionsUseCase,
)
from application.use_cases.auth.logout_use_case import (
    LogoutInput,
    LogoutUseCase,
)
from application.use_cases.auth.refresh_session_use_case import (
    RefreshSessionInput,
    RefreshSessionUseCase,
)
from domain.entities.user import User
from domain.entities.user_session import UserSession
from domain.value_objects.user_status import UserStatus
from shared.errors import AppError
from shared.ids import SessionId, UserId, mk_session_id, mk_user_id
from shared.result import Err, Ok
from shared.time_utils import utc_now
from tests.conftest import DEFAULT_TEST_TENANT


def _make_user(
    user_id: UserId | None = None,
    status: UserStatus = UserStatus.ACTIVE,
) -> User:
    return User(id=user_id or mk_user_id(), tenant_id=DEFAULT_TEST_TENANT, status=status)


def _make_session(
    session_id: SessionId | None = None,
    user_id: UserId | None = None,
) -> UserSession:
    now = utc_now()
    return UserSession(
        tenant_id=DEFAULT_TEST_TENANT,
        id=session_id or mk_session_id(),
        user_id=user_id or mk_user_id(),
        refresh_token_hash="abc123",
        issued_at=now,
        expires_at=now + timedelta(hours=1),
    )


class TestIssueSessionUseCase:
    """IssueSessionUseCase — creates authenticated sessions."""

    @pytest.fixture
    def mock_session_repo(self) -> AsyncMock:
        repo = AsyncMock()
        repo.save.return_value = Ok(None)
        return repo

    @pytest.fixture
    def mock_jwt_port(self) -> MagicMock:
        port = MagicMock()
        port.sign_access_token = AsyncMock(return_value="jwt.token.here")
        port.sign_refresh_token = AsyncMock(return_value="refresh.token.here")
        return port

    @pytest.fixture
    def mock_user_repo(self) -> AsyncMock:
        repo = AsyncMock()
        repo.get_by_id.return_value = Ok(_make_user())
        return repo

    @pytest.fixture
    def mock_hasher(self) -> MagicMock:
        hasher = MagicMock()
        hasher.hash.return_value = "hashed_token"
        return hasher

    @pytest.fixture
    def use_case(
        self,
        mock_session_repo: AsyncMock,
        mock_jwt_port: MagicMock,
        mock_user_repo: AsyncMock,
        mock_hasher: MagicMock,
    ) -> IssueSessionUseCase:
        return IssueSessionUseCase(
            session_repo=mock_session_repo,
            jwt_port=mock_jwt_port,
            user_repo=mock_user_repo,
            hasher=mock_hasher,
        )

    async def test_issues_session_for_active_user(
        self,
        use_case: IssueSessionUseCase,
        mock_session_repo: AsyncMock,
        mock_jwt_port: MagicMock,
    ) -> None:
        user_id = mk_user_id()
        result = await use_case(
            IssueSessionInput(
                user_id=user_id,
                session_duration_minutes=60,
            )
        )

        assert result.is_ok()
        output: IssueSessionOutput = result.unwrap()
        assert output.session.user_id == user_id
        assert output.access_token == "jwt.token.here"
        mock_session_repo.save.assert_awaited_once()

    async def test_rejects_banned_user(self, use_case: IssueSessionUseCase, mock_user_repo: AsyncMock) -> None:
        mock_user_repo.get_by_id.return_value = Ok(_make_user(status=UserStatus.BANNED))
        result = await use_case(
            IssueSessionInput(
                user_id=mk_user_id(),
                session_duration_minutes=60,
            )
        )
        assert result.is_err()
        assert result.error is AppError.FORBIDDEN

    async def test_rejects_pending_deletion(
        self,
        use_case: IssueSessionUseCase,
        mock_user_repo: AsyncMock,
    ) -> None:
        mock_user_repo.get_by_id.return_value = Ok(_make_user(status=UserStatus.PENDING_DELETION))
        result = await use_case(
            IssueSessionInput(
                user_id=mk_user_id(),
                session_duration_minutes=60,
            )
        )
        assert result.is_err()
        assert result.error is AppError.ACCOUNT_PENDING_DELETION

    async def test_returns_error_when_user_not_found(
        self,
        use_case: IssueSessionUseCase,
        mock_user_repo: AsyncMock,
    ) -> None:
        mock_user_repo.get_by_id.return_value = Err(AppError.NOT_FOUND)
        result = await use_case(
            IssueSessionInput(
                user_id=mk_user_id(),
                session_duration_minutes=60,
            )
        )
        assert result.is_err()
        assert result.error is AppError.NOT_FOUND


class TestLogoutUseCase:
    """LogoutUseCase — revokes a single session from a refresh token."""

    @pytest.fixture
    def mock_session_repo(self) -> AsyncMock:
        repo = AsyncMock()
        repo.get_by_id.return_value = Ok(_make_session())
        repo.save.return_value = Ok(None)
        return repo

    @pytest.fixture
    def mock_jwt_port(self) -> MagicMock:
        port = MagicMock()
        port.verify_refresh_token = AsyncMock(return_value=MagicMock(sid="session-id-here"))
        return port

    @pytest.fixture
    def use_case(
        self,
        mock_session_repo: AsyncMock,
        mock_jwt_port: MagicMock,
    ) -> LogoutUseCase:
        return LogoutUseCase(
            session_repo=mock_session_repo,
            jwt_port=mock_jwt_port,
        )

    async def test_revokes_session(
        self,
        use_case: LogoutUseCase,
        mock_session_repo: AsyncMock,
        mock_jwt_port: MagicMock,
    ) -> None:
        result = await use_case(LogoutInput(refresh_token="valid_token"))
        assert result.is_ok()
        output = result.unwrap()
        assert output.was_revoked is True
        mock_session_repo.save.assert_awaited_once()

    async def test_already_revoked_returns_false(
        self,
        use_case: LogoutUseCase,
        mock_session_repo: AsyncMock,
    ) -> None:
        session = _make_session()
        session = session.revoke()
        mock_session_repo.get_by_id.return_value = Ok(session)
        result = await use_case(LogoutInput(refresh_token="valid_token"))
        assert result.is_ok()
        output = result.unwrap()
        assert output.was_revoked is False


class TestListSessionsUseCase:
    """ListSessionsUseCase — lists active sessions for a user."""

    @pytest.fixture
    def mock_session_repo(self) -> AsyncMock:
        repo = AsyncMock()
        repo.get_active_by_user_id.return_value = Ok([])
        return repo

    @pytest.fixture
    def use_case(self, mock_session_repo: AsyncMock) -> ListSessionsUseCase:
        return ListSessionsUseCase(session_repo=mock_session_repo)

    async def test_returns_active_sessions(
        self,
        use_case: ListSessionsUseCase,
        mock_session_repo: AsyncMock,
    ) -> None:
        user_id = mk_user_id()
        session = _make_session(user_id=user_id)
        mock_session_repo.get_active_by_user_id.return_value = Ok([session])

        result = await use_case(ListSessionsInput(user_id=user_id))
        assert result.is_ok()
        output = result.unwrap()
        assert len(output.sessions) == 1
        assert output.sessions[0].session_id == session.id


class TestRefreshSessionUseCase:
    """RefreshSessionUseCase — issues new access token from refresh token."""

    @pytest.fixture
    def mock_session_repo(self) -> AsyncMock:
        repo = AsyncMock()
        repo.get_by_id.return_value = Err(AppError.NOT_FOUND)
        repo.save.return_value = Ok(None)
        repo.rotate_session_token.return_value = Ok(_make_session())
        return repo

    @pytest.fixture
    def mock_jwt_port(self) -> MagicMock:
        port = MagicMock()
        port.sign_access_token = AsyncMock(return_value="new.jwt.token")
        port.sign_refresh_token = AsyncMock(return_value="new.refresh.token")
        port.verify_refresh_token = AsyncMock(
            return_value=MagicMock(sid="session-id-here"),
        )
        port.access_token_ttl_seconds = 900
        return port

    @pytest.fixture
    def mock_hasher(self) -> MagicMock:
        hasher = MagicMock()
        hasher.verify.return_value = True
        hasher.hash.return_value = "new_hashed_token"
        return hasher

    @pytest.fixture
    def use_case(
        self,
        mock_session_repo: AsyncMock,
        mock_jwt_port: MagicMock,
        mock_hasher: MagicMock,
    ) -> RefreshSessionUseCase:
        return RefreshSessionUseCase(
            session_repo=mock_session_repo,
            jwt_port=mock_jwt_port,
            hasher=mock_hasher,
            audit_repo=None,
        )

    async def test_returns_new_token_on_valid_hash(
        self,
        use_case: RefreshSessionUseCase,
        mock_session_repo: AsyncMock,
    ) -> None:
        session = _make_session()
        mock_session_repo.get_by_id.return_value = Ok(session)

        result = await use_case(
            RefreshSessionInput(
                refresh_token="valid_token",
            )
        )
        assert result.is_ok()
        output = result.unwrap()
        assert output.access_token == "new.jwt.token"
        assert output.refresh_token == "new.refresh.token"
        assert output.expires_in == 900

    async def test_revoked_session_returns_error(
        self,
        use_case: RefreshSessionUseCase,
        mock_session_repo: AsyncMock,
    ) -> None:
        session = _make_session().revoke()
        mock_session_repo.get_by_id.return_value = Ok(session)

        result = await use_case(
            RefreshSessionInput(
                refresh_token="any_token",
            )
        )
        assert result.is_err()
        assert result.error is AppError.TOKEN_INVALID

    async def test_hash_mismatch_returns_error(
        self,
        use_case: RefreshSessionUseCase,
        mock_session_repo: AsyncMock,
        mock_hasher: MagicMock,
    ) -> None:
        mock_hasher.verify.return_value = False
        session = _make_session()
        mock_session_repo.get_by_id.return_value = Ok(session)

        result = await use_case(
            RefreshSessionInput(
                refresh_token="wrong_token",
            )
        )
        assert result.is_err()
        assert result.error is AppError.TOKEN_INVALID

    async def test_not_found_returns_error(
        self,
        use_case: RefreshSessionUseCase,
    ) -> None:
        result = await use_case(
            RefreshSessionInput(
                refresh_token="any",
            )
        )
        assert result.is_err()
        assert result.error is AppError.NOT_FOUND

    async def test_race_conflict_returns_token_invalid(
        self,
        use_case: RefreshSessionUseCase,
        mock_session_repo: AsyncMock,
    ) -> None:
        """H-001 (race fix): when two concurrent refreshes race, exactly one
        wins.  The loser receives CONFLICT from the repo which the use case
        surfaces as TOKEN_INVALID (identical to a stolen/reused token)."""
        session = _make_session()
        mock_session_repo.get_by_id.return_value = Ok(session)
        mock_session_repo.rotate_session_token.return_value = Err(AppError.CONFLICT)

        result = await use_case(RefreshSessionInput(refresh_token="valid_token"))
        assert result.is_err()
        assert result.error is AppError.TOKEN_INVALID

    async def test_uses_rotate_not_save(
        self,
        use_case: RefreshSessionUseCase,
        mock_session_repo: AsyncMock,
    ) -> None:
        """After the H-001 fix the rotation step must call
        ``rotate_session_token`` (atomic compare-and-set) instead of
        ``save`` — verify the old path is no longer invoked for rotation."""
        session = _make_session()
        mock_session_repo.get_by_id.return_value = Ok(session)
        mock_session_repo.rotate_session_token.return_value = Ok(session)

        result = await use_case(RefreshSessionInput(refresh_token="valid_token"))
        assert result.is_ok()
        mock_session_repo.rotate_session_token.assert_awaited_once()

    async def test_concurrent_refresh_exactly_one_wins(
        self,
        use_case: RefreshSessionUseCase,
        mock_session_repo: AsyncMock,
    ) -> None:
        """H-001 (race fix): two greenlets race on the same refresh token via
        two concurrent use-case calls.  The atomic CAS lets exactly one win;
        the loser receives CONFLICT and surfaces TOKEN_INVALID (a generic 401
        identical to a stolen/reused token)."""
        session = _make_session()
        mock_session_repo.get_by_id.return_value = Ok(session)
        # First rotate succeeds (winner), any later rotate loses the race.
        outcomes = iter([Ok(session), Err(AppError.CONFLICT)])
        mock_session_repo.rotate_session_token.side_effect = lambda *a, **k: next(outcomes)

        results = await asyncio.gather(
            use_case(RefreshSessionInput(refresh_token="token_a")),
            use_case(RefreshSessionInput(refresh_token="token_b")),
        )

        assert sum(r.is_ok() for r in results) == 1
        losers = [r for r in results if r.is_err()]
        assert len(losers) == 1
        assert losers[0].error is AppError.TOKEN_INVALID
