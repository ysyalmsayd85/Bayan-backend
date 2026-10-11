"""Phase 1 hardening regressions — F-17 BOT_TOKEN decoupling (+ 5.6 auth items)."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from application.use_cases.auth.login_with_telegram_use_case import (
    LoginWithTelegramInput,
    LoginWithTelegramUseCase,
)
from config import get_auth_settings
from shared.errors import AppError
from shared.result import Ok


@pytest.fixture(autouse=True)
def _clear_auth_settings_cache() -> None:
    get_auth_settings.cache_clear()


@pytest.fixture
def _auth_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "x" * 32)
    monkeypatch.setenv("ADMIN_ID", "42")
    monkeypatch.setenv("DATABASE_URL", "sqlite+aiosqlite:///./test.db")
    monkeypatch.delenv("BOT_TOKEN", raising=False)


@pytest.mark.usefixtures("_auth_env")
class TestBotTokenOptional:
    def test_auth_settings_missing_bot_token_boots(self) -> None:
        settings = get_auth_settings()
        assert settings.BOT_TOKEN is None

    def test_auth_settings_blank_bot_token_boots(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("BOT_TOKEN", "   ")
        settings = get_auth_settings()
        assert settings.BOT_TOKEN is None

    def test_auth_settings_with_bot_token_kept(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("BOT_TOKEN", "123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11")
        settings = get_auth_settings()
        assert settings.BOT_TOKEN == "123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11"


@pytest.mark.asyncio
class TestTelegramLoginNotConfigured:
    def _use_case(self, login_event_repo: AsyncMock) -> LoginWithTelegramUseCase:
        return LoginWithTelegramUseCase(
            telegram_adapter=None,
            hasher=MagicMock(),
            resolve_identity_use_case=MagicMock(),
            issue_session_use_case=MagicMock(),
            user_repo=MagicMock(),
            identity_repo=MagicMock(),
            login_event_repo=login_event_repo,
        )

    async def test_returns_err_when_no_adapter(self) -> None:
        login_event_repo = AsyncMock()
        login_event_repo.create = AsyncMock(return_value=Ok(MagicMock()))
        use_case = self._use_case(login_event_repo)
        result = await use_case(LoginWithTelegramInput(auth_data={"id": "1", "hash": "deadbeef"}))
        assert result.is_err()
        assert result.unwrap_err() == AppError.TOKEN_INVALID
        login_event_repo.create.assert_awaited_once()


# ── 5.6.3 — Challenge-token binding (jti + device fingerprint) ──────────────


@pytest.mark.asyncio
class TestChallengeTokenBinding:
    def _adapter(self) -> Any:
        from infrastructure.adapters.jwt_adapter import JwtAdapter

        return JwtAdapter(
            secret_key="x" * 32,
            issuer="test-issuer",
            audience="test-audience",
        )

    async def test_signed_token_carries_jti(self) -> None:
        from application.ports.external.jwt_port import ChallengeTokenClaims
        from shared.ids import UserId

        adapter = self._adapter()
        token = await adapter.sign_challenge_token(UserId("u-1"), device="UA-firefox-1")
        claims = await adapter.verify_challenge_token(token, device="UA-firefox-1")
        assert isinstance(claims, ChallengeTokenClaims)
        assert claims.jti
        assert claims.device

    async def test_verify_rejects_other_device(self) -> None:
        from shared.errors import TokenInvalidError
        from shared.ids import UserId

        adapter = self._adapter()
        token = await adapter.sign_challenge_token(UserId("u-1"), device="UA-origin")
        with pytest.raises(TokenInvalidError):
            await adapter.verify_challenge_token(token, device="UA-attacker")

    async def test_verify_accepts_no_device_check(self) -> None:
        from shared.ids import UserId

        adapter = self._adapter()
        token = await adapter.sign_challenge_token(UserId("u-1"), device="UA-origin")
        claims = await adapter.verify_challenge_token(token)
        assert claims.sub == "u-1"


# ── 5.6.4 — OTP codes never stored raw ──────────────────────────────────────


class TestOtpCodeHashed:
    def test_hash_is_not_raw_code_and_is_deterministic(self) -> None:
        from shared.codes import hash_otp_code

        digest = hash_otp_code("123456")
        assert digest != "123456"
        assert hash_otp_code("123456") == digest
        assert hash_otp_code("654321") != digest

    def test_send_and_verify_use_same_digest_key(self) -> None:
        import secrets

        from shared.codes import hash_otp_code

        code = str(secrets.randbelow(900000) + 100000)
        send_key = f"otp:login:u-1:{hash_otp_code(code)}"
        verify_key = f"otp:login:u-1:{hash_otp_code(code)}"
        assert send_key == verify_key
        assert code not in send_key


# ── 5.6.6 — report_review requires a real review row ────────────────────────


@pytest.mark.asyncio
class TestReportReviewRequiresRow:
    async def test_ok_none_is_treated_as_not_found(self) -> None:
        from application.use_cases.compliance.report_review_uc import (
            ReportReviewInput,
            ReportReviewUseCase,
        )
        from shared.result import Ok

        review_repo = MagicMock()
        review_repo.get_review = AsyncMock(return_value=Ok(None))
        content_report_repo = MagicMock()
        content_report_repo.create = AsyncMock()
        uc = ReportReviewUseCase(
            content_report_repo=content_report_repo,
            review_repo=review_repo,
        )
        outcome = await uc(ReportReviewInput(review_id="rev-1", reason="spam"))
        assert outcome.is_err()
        assert outcome.unwrap_err() == AppError.NOT_FOUND
        content_report_repo.create.assert_not_awaited()
