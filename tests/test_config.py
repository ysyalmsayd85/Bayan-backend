"""Tests for config modules: settings, constants, conv_states."""

from __future__ import annotations

import pytest

from config.constants import (
    ANTI_FLOOD_SECONDS,
    BACK_BTN,
    BOOKS_PER_PAGE,
    CANCEL_BTN,
    CB_ADM_NS,
    CB_BOOK,
    CB_CATUP,
    CB_PAGE,
    CB_REQ,
    CB_SEND,
    CB_SRCH,
    LIBRARY_BTN,
    SEARCH_BTN,
)
from config.conv_states import (
    ADMIN_BAN_USER,
    ADMIN_BROADCAST,
    ADMIN_DELETE_BOOK,
    ADMIN_EDIT_BOOK,
    ADMIN_EDIT_FIELD,
    ADMIN_MAIN,
    ADMIN_UNBAN_USER,
    SEARCH_AUTHOR,
    SEARCH_QUERY,
    UPLOAD_AUTHOR,
    UPLOAD_CATEGORY,
    UPLOAD_DESC,
    UPLOAD_TITLE,
)
from config.settings import Settings, get_settings


class TestConstants:
    def test_book_per_page_is_positive(self) -> None:
        assert BOOKS_PER_PAGE > 0

    def test_anti_flood_positive(self) -> None:
        assert ANTI_FLOOD_SECONDS > 0

    def test_button_labels_are_strings(self) -> None:
        for label in (BACK_BTN, SEARCH_BTN, CANCEL_BTN, LIBRARY_BTN):
            assert isinstance(label, str)
            assert len(label) > 0

    def test_callback_prefixes_are_short(self) -> None:
        for prefix in (CB_BOOK, CB_SEND, CB_PAGE, CB_SRCH, CB_CATUP, CB_REQ, CB_ADM_NS):
            assert isinstance(prefix, str)
            assert len(prefix) <= 16


class TestConvStates:
    def test_upload_states_in_range(self) -> None:
        assert 0 <= UPLOAD_TITLE <= 9
        assert 0 <= UPLOAD_AUTHOR <= 9
        assert 0 <= UPLOAD_DESC <= 9
        assert 0 <= UPLOAD_CATEGORY <= 9

    def test_search_states_in_range(self) -> None:
        assert 10 <= SEARCH_QUERY <= 19
        assert 10 <= SEARCH_AUTHOR <= 19

    def test_admin_states_in_range(self) -> None:
        assert 20 <= ADMIN_MAIN <= 39
        assert 20 <= ADMIN_BROADCAST <= 39
        assert 20 <= ADMIN_BAN_USER <= 39
        assert 20 <= ADMIN_UNBAN_USER <= 39
        assert 20 <= ADMIN_DELETE_BOOK <= 39
        assert 20 <= ADMIN_EDIT_BOOK <= 39
        assert 20 <= ADMIN_EDIT_FIELD <= 39

    def test_all_states_unique(self) -> None:
        states = [
            UPLOAD_TITLE,
            UPLOAD_AUTHOR,
            UPLOAD_DESC,
            UPLOAD_CATEGORY,
            SEARCH_QUERY,
            SEARCH_AUTHOR,
            ADMIN_MAIN,
            ADMIN_BROADCAST,
            ADMIN_BAN_USER,
            ADMIN_UNBAN_USER,
            ADMIN_DELETE_BOOK,
            ADMIN_EDIT_BOOK,
            ADMIN_EDIT_FIELD,
        ]
        assert len(states) == len(set(states))


class TestSettings:
    def test_get_settings_returns_singleton(self, monkeypatch: pytest.MonkeyPatch) -> None:
        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        get_settings.cache_clear()
        s1 = get_settings()
        s2 = get_settings()
        assert s1 is s2

    def test_settings_require_env_vars(self, monkeypatch: pytest.MonkeyPatch) -> None:
        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        monkeypatch.delenv("REDIS_URL", raising=False)
        get_settings.cache_clear()
        s = get_settings()
        assert s.BOT_TOKEN == "test:bot"
        assert s.ADMIN_ID == 42
        assert s.GROQ_API_KEY == "gsk_test_key"
        assert s.STORAGE_BACKEND == "local"
        assert s.REDIS_URL == "redis://localhost:6379/0"

    def test_r2_endpoint_from_account_id(self, monkeypatch: pytest.MonkeyPatch) -> None:
        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
            "R2_ACCOUNT_ID": "myaccount",
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        get_settings.cache_clear()
        s = get_settings()
        assert s.effective_r2_endpoint == "https://myaccount.r2.cloudflarestorage.com"

    def test_r2_endpoint_explicit(self, monkeypatch: pytest.MonkeyPatch) -> None:
        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
            "R2_ENDPOINT_URL": "https://minio.local:9000",
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        get_settings.cache_clear()
        s = get_settings()
        assert s.effective_r2_endpoint == "https://minio.local:9000"

    def test_r2_endpoint_none_when_unconfigured(self, monkeypatch: pytest.MonkeyPatch) -> None:
        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        get_settings.cache_clear()
        s = get_settings()
        assert s.effective_r2_endpoint is None

    def test_storage_backend_r2_requires_creds(self, monkeypatch: pytest.MonkeyPatch) -> None:
        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
            "STORAGE_BACKEND": "r2",
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        get_settings.cache_clear()
        with pytest.raises(ValueError, match="STORAGE_BACKEND='r2' requires"):
            get_settings()

    def test_storage_backend_r2_with_creds(self, monkeypatch: pytest.MonkeyPatch) -> None:
        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
            "STORAGE_BACKEND": "r2",
            "R2_ACCESS_KEY_ID": "access123",
            "R2_SECRET_ACCESS_KEY": "secret456",
            "R2_BUCKET": "my-bucket",
            "R2_PUBLIC_BASE_URL": "https://files.example.com",
            "R2_ACCOUNT_ID": "acct789",
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        get_settings.cache_clear()
        s = get_settings()
        assert s.STORAGE_BACKEND == "r2"
        assert s.R2_ACCESS_KEY_ID == "access123"

    def test_r2_public_url_validated(self, monkeypatch: pytest.MonkeyPatch) -> None:
        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
            "R2_PUBLIC_BASE_URL": "not-a-url",
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        get_settings.cache_clear()
        with pytest.raises(ValueError, match="must be an absolute URL"):
            get_settings()

    def test_admin_username_no_at(self, monkeypatch: pytest.MonkeyPatch) -> None:
        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
            "ADMIN_USERNAME": "@realadmin",
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        get_settings.cache_clear()
        s = get_settings()
        assert s.ADMIN_USERNAME == "realadmin"

    def test_admin_username_empty_returns_none(self, monkeypatch: pytest.MonkeyPatch) -> None:
        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
            "ADMIN_USERNAME": "",
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        get_settings.cache_clear()
        s = get_settings()
        assert s.ADMIN_USERNAME is None

    def test_hmac_key_too_short(self, monkeypatch: pytest.MonkeyPatch) -> None:
        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "short",
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        get_settings.cache_clear()
        with pytest.raises(ValueError, match="at least 32 bytes"):
            get_settings()

    def test_admin_id_zero_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "0",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        get_settings.cache_clear()
        with pytest.raises(ValueError, match="positive integer"):
            get_settings()

    def test_invalid_storage_backend(self, monkeypatch: pytest.MonkeyPatch) -> None:
        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
            "STORAGE_BACKEND": "s3",
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        get_settings.cache_clear()
        with pytest.raises(ValueError, match="must be 'local' or 'r2'"):
            get_settings()

    def test_bot_token_empty_allowed_for_api_only(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """F-17: an empty BOT_TOKEN must not block API-only boot."""
        required = {
            "BOT_TOKEN": "",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        get_settings.cache_clear()
        s = get_settings()
        assert s.BOT_TOKEN is None

    def test_bot_token_missing_allowed_for_api_only(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """F-17: a missing BOT_TOKEN must not block API-only boot."""
        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        monkeypatch.delenv("BOT_TOKEN", raising=False)
        get_settings.cache_clear()
        s = get_settings()
        assert s.BOT_TOKEN is None

    def test_r2_public_url_trailing_slash_stripped(self, monkeypatch: pytest.MonkeyPatch) -> None:
        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
            "R2_PUBLIC_BASE_URL": "https://files.example.com/",
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        get_settings.cache_clear()
        s = get_settings()
        assert s.R2_PUBLIC_BASE_URL == "https://files.example.com"

    def test_admin_full_name_default_none(self, monkeypatch: pytest.MonkeyPatch) -> None:
        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        monkeypatch.delenv("ADMIN_FULL_NAME", raising=False)
        monkeypatch.delenv("ADMIN_USERNAME", raising=False)
        get_settings.cache_clear()
        s = get_settings()
        assert s.ADMIN_FULL_NAME is None
        assert s.ADMIN_USERNAME is None

    def test_proxies_default_none(self, monkeypatch: pytest.MonkeyPatch) -> None:
        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        get_settings.cache_clear()
        s = get_settings()
        assert s.PROXIES is None

    def test_tracemalloc_default_false(self, monkeypatch: pytest.MonkeyPatch) -> None:
        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        get_settings.cache_clear()
        s = get_settings()
        assert s.ENABLE_TRACEMALLOC is False

    def test_cookie_secure_defaults_false_in_dev(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """R8: cookie-mode refresh must work over plain http://localhost in dev."""
        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
            "ENVIRONMENT": "development",
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        monkeypatch.delenv("COOKIE_SECURE", raising=False)
        get_settings.cache_clear()
        s = get_settings()
        assert s.COOKIE_SECURE is False

    def test_cookie_secure_defaults_true_in_prod(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """R8: production keeps the Secure flag by default."""
        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
            "ENVIRONMENT": "production",
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        monkeypatch.delenv("COOKIE_SECURE", raising=False)
        get_settings.cache_clear()
        s = get_settings()
        assert s.COOKIE_SECURE is True

    def test_cookie_secure_explicit_override(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """R8: an explicit COOKIE_SECURE value overrides the environment default."""
        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
            "ENVIRONMENT": "development",
            "COOKIE_SECURE": "true",
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        get_settings.cache_clear()
        s = get_settings()
        assert s.COOKIE_SECURE is True

    def test_cookie_secure_disabled_in_prod_warns(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        """R8: emitting a warning when production runs without Secure cookies."""
        import logging

        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
            "ENVIRONMENT": "production",
            "COOKIE_SECURE": "false",
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        get_settings.cache_clear()
        with caplog.at_level(logging.WARNING, logger="bayan.settings"):
            s = get_settings()
        assert s.COOKIE_SECURE is False
        assert any("COOKIE_SECURE=false in production" in r.message for r in caplog.records)

    def test_r2_presign_expiry_default(self, monkeypatch: pytest.MonkeyPatch) -> None:
        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        get_settings.cache_clear()
        s = get_settings()
        assert s.R2_PRESIGN_EXPIRY == 3600

    def test_super_admin_emails_default_empty(self, monkeypatch: pytest.MonkeyPatch) -> None:
        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        monkeypatch.delenv("SUPER_ADMIN_EMAILS", raising=False)
        get_settings.cache_clear()
        s = get_settings()
        assert s.SUPER_ADMIN_EMAILS == []

    def test_super_admin_emails_normalised(self, monkeypatch: pytest.MonkeyPatch) -> None:
        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
            "SUPER_ADMIN_EMAILS": "Owner@Example.com , ,  CoFounder@TEST.com ",
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        get_settings.cache_clear()
        s = get_settings()
        assert s.SUPER_ADMIN_EMAILS == ["owner@example.com", "cofounder@test.com"]

    def test_super_admin_emails_single(self, monkeypatch: pytest.MonkeyPatch) -> None:
        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
            "SUPER_ADMIN_EMAILS": " Solo@Example.com ",
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        get_settings.cache_clear()
        s = get_settings()
        assert s.SUPER_ADMIN_EMAILS == ["solo@example.com"]

    def _clear_cors_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("CORS_ORIGINS", raising=False)
        monkeypatch.delenv("API_CORS_ORIGINS", raising=False)

    def test_cors_origins_plain_env_name_is_accepted(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Regression: the runtime warning says to set CORS_ORIGINS; it must work."""
        self._clear_cors_env(monkeypatch)
        monkeypatch.setenv("CORS_ORIGINS", "https://a.example.com,https://b.example.com")
        assert Settings().CORS_ORIGINS == ["https://a.example.com", "https://b.example.com"]

    def test_cors_origins_legacy_env_name_still_accepted(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._clear_cors_env(monkeypatch)
        monkeypatch.setenv("API_CORS_ORIGINS", "https://legacy.example.com")
        assert Settings().CORS_ORIGINS == ["https://legacy.example.com"]

    def test_cors_origins_json_form_still_accepted(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._clear_cors_env(monkeypatch)
        monkeypatch.setenv("CORS_ORIGINS", '["https://json.example.com"]')
        assert Settings().CORS_ORIGINS == ["https://json.example.com"]

    def test_cors_origins_trailing_slash_stripped(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._clear_cors_env(monkeypatch)
        monkeypatch.setenv("CORS_ORIGINS", "https://slash.example.com/")
        assert Settings().CORS_ORIGINS == ["https://slash.example.com"]

    def test_railway_frontend_url_trailing_slash_stripped(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._clear_cors_env(monkeypatch)
        s = Settings(ENVIRONMENT="production", RAILWAY_FRONTEND_URL="https://front.example.com/")
        assert s.cors_origins == ["https://front.example.com"]

    def test_plain_cors_env_beats_railway_fallback(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._clear_cors_env(monkeypatch)
        monkeypatch.setenv("CORS_ORIGINS", "https://explicit.example.com")
        s = Settings(RAILWAY_FRONTEND_URL="https://front.example.com")
        assert s.cors_origins == ["https://explicit.example.com"]

    def _clear_trusted_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("TRUSTED_HOSTS", raising=False)

    def test_trusted_hosts_comma_separated_env_is_accepted(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Regression: a plain comma-separated TRUSTED_HOSTS must not crash startup."""
        self._clear_trusted_env(monkeypatch)
        monkeypatch.setenv("TRUSTED_HOSTS", "api.example.com, *.example.com")
        s = Settings()
        assert s.TRUSTED_HOSTS == ["api.example.com", "*.example.com"]
        assert s.trusted_hosts == ["api.example.com", "*.example.com"]

    def test_trusted_hosts_json_form_still_accepted(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._clear_trusted_env(monkeypatch)
        monkeypatch.setenv("TRUSTED_HOSTS", '["api.example.com"]')
        assert Settings().TRUSTED_HOSTS == ["api.example.com"]

    def test_trusted_hosts_empty_string_falls_back_to_derived(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._clear_trusted_env(monkeypatch)
        monkeypatch.setenv("TRUSTED_HOSTS", "")
        s = Settings(ENVIRONMENT="production")
        assert s.TRUSTED_HOSTS == []
        assert "*.railway.app" in s.trusted_hosts

    def _env(self, monkeypatch: pytest.MonkeyPatch, **extra: str) -> None:
        required = {
            "BOT_TOKEN": "test:bot",
            "ADMIN_ID": "42",
            "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
            "GROQ_API_KEY": "gsk_test_key",
            "AUDIT_HMAC_KEY": "x" * 32,
            **extra,
        }
        for key, val in required.items():
            monkeypatch.setenv(key, val)
        get_settings.cache_clear()
