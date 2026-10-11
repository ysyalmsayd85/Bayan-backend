"""Tests for infrastructure/env_helpers.py."""

from __future__ import annotations

from infrastructure.env_helpers import optional_env, require_env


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
