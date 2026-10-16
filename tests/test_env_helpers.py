"""Tests for infrastructure/env_helpers.py."""

from __future__ import annotations

from infrastructure.env_helpers import optional_env, require_env, to_async_dsn


class TestRequireEnv:
    def test_returns_value_when_set(self, monkeypatch) -> None:
        monkeypatch.setenv("MY_VAR", "hello")
        assert require_env("MY_VAR") == "hello"

    def test_raises_when_missing(self) -> None:
        import pytest

        with pytest.raises(RuntimeError, match="MY_VAR"):
            require_env("MY_VAR")

    def test_raises_when_empty(self, monkeypatch) -> None:
        monkeypatch.setenv("MY_VAR", "")
        import pytest

        with pytest.raises(RuntimeError):
            require_env("MY_VAR")


class TestOptionalEnv:
    def test_returns_value_when_set(self, monkeypatch) -> None:
        monkeypatch.setenv("OPT_VAR", "world")
        assert optional_env("OPT_VAR") == "world"

    def test_returns_default_when_missing(self) -> None:
        assert optional_env("MISSING_OPT", default="default_val") == "default_val"

    def test_returns_default_when_empty(self, monkeypatch) -> None:
        monkeypatch.setenv("OPT_VAR", "")
        assert optional_env("OPT_VAR", default="fallback") == "fallback"

    def test_defaults_to_none(self) -> None:
        assert optional_env("MISSING_OPT") is None


class TestToAsyncDsn:
    def test_converts_postgres_to_asyncpg(self) -> None:
        result = to_async_dsn("postgresql://user:pass@host:5432/db")
        assert result.startswith("postgresql+asyncpg://")

    def test_preserves_asyncpg_if_present(self) -> None:
        url = "postgresql+asyncpg://user:pass@host:5432/db"
        assert to_async_dsn(url) == url

    def test_strips_channel_binding(self) -> None:
        result = to_async_dsn("postgresql://user:pass@host:5432/db?sslmode=require&channel_binding=require")
        assert "channel_binding" not in result
        assert "ssl=require" in result

    def test_handles_multiple_unsupported_params(self) -> None:
        result = to_async_dsn("postgresql://user:pass@host/db?channel_binding=require&sslmode=verify-full&other=keep")
        assert "channel_binding" not in result
        assert "ssl=verify-full" in result
        assert "other=keep" in result

    def test_passes_through_non_postgres(self) -> None:
        url = "sqlite+aiosqlite:///test.db"
        assert to_async_dsn(url) == url
