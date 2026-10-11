"""Tests for presentation/api/dependencies.py — DI helpers + error mapping."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from presentation.api.dependencies import (
    app_error_to_status,
    get_container,
    http_error,
    resolve_dep,
)
from shared.errors import AppError


class TestGetContainer:
    """Tests for get_container."""

    def test_container_exists(self) -> None:
        request = MagicMock()
        request.app.state.deps = {"key": "value"}
        result = get_container(request)
        assert result == {"key": "value"}

    def test_container_missing_503(self) -> None:
        request = MagicMock()
        request.app.state.deps = None
        with pytest.raises(HTTPException) as exc:
            get_container(request)
        assert exc.value.status_code == 503

    def test_no_deps_attr_503(self) -> None:
        request = MagicMock()
        del request.app.state.deps
        with pytest.raises(HTTPException):
            get_container(request)


class TestResolveDep:
    """Tests for resolve_dep."""

    def test_found(self) -> None:
        container = MagicMock()
        container.resolve = lambda key: {str: "fake_repo"}[key]
        result: str = resolve_dep(container, str, "FakeRepo")
        assert result == "fake_repo"

    def test_not_found_503(self) -> None:
        def _raise(key: object) -> object:
            raise KeyError(key)

        container = MagicMock()
        container.resolve = _raise
        with pytest.raises(HTTPException) as exc:
            resolve_dep(container, str, "missing_key")
        assert exc.value.status_code == 503

    def test_no_resolve_method_503(self) -> None:
        container = MagicMock()
        del container.resolve
        with pytest.raises(HTTPException):
            resolve_dep(container, str, "x")


class TestAppErrorToStatus:
    """Tests for app_error_to_status."""

    def test_not_found(self) -> None:
        assert app_error_to_status(AppError.NOT_FOUND) == 404

    def test_invalid_input(self) -> None:
        assert app_error_to_status(AppError.INVALID_INPUT) == 400

    def test_conflict(self) -> None:
        assert app_error_to_status(AppError.CONFLICT) == 409

    def test_forbidden(self) -> None:
        assert app_error_to_status(AppError.FORBIDDEN) == 403

    def test_rate_limited(self) -> None:
        assert app_error_to_status(AppError.RATE_LIMITED) == 429

    def test_internal_default(self) -> None:
        assert app_error_to_status(AppError.INTERNAL) == 500

    def test_storage_unavailable(self) -> None:
        assert app_error_to_status(AppError.STORAGE_UNAVAILABLE) == 503

    def test_unknown_returns_500(self) -> None:
        assert app_error_to_status("UNKNOWN") == 500  # type: ignore[arg-type]


class TestHttpError:
    """Tests for http_error helper."""

    def test_basic(self) -> None:
        exc = http_error(AppError.NOT_FOUND)
        assert exc.status_code == 404
        assert exc.detail["code"] == "NOT_FOUND"
        assert exc.detail["detail"] == "NOT_FOUND"

    def test_custom_detail(self) -> None:
        exc = http_error(AppError.NOT_FOUND, detail="Book not found")
        assert exc.detail["detail"] == "Book not found"
        assert exc.detail["code"] == "NOT_FOUND"
