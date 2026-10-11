"""Tests for presentation/api/routers/health.py."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import Request

from presentation.api.routers.health import (
    LIVENESS_OK,
    _check_disk,
    _check_llm,
    health_liveness,
    root,
)


class TestLiveness:
    def test_liveness_ok(self) -> None:
        assert LIVENESS_OK["status"] == "ok"

    async def test_health_liveness_endpoint(self) -> None:
        result = await health_liveness()
        assert result["status"] == "ok"


class TestRoot:
    async def test_root_endpoint(self) -> None:
        with patch("config.settings.get_settings") as mock_settings:
            mock_settings.return_value.EXPOSE_API_DOCS = True
            result = await root()
            assert "service" in result
            assert "docs" in result
            assert "health" in result


class TestCheckDisk:
    def test_disk_check_returns_ok(self) -> None:
        result = _check_disk()
        assert "status" in result
        assert result["status"] in ("ok", "low")

    @patch("presentation.api.routers.health.shutil.disk_usage")
    def test_disk_check_error_handled(self, mock_disk_usage: MagicMock) -> None:
        mock_disk_usage.side_effect = PermissionError("no access")
        result = _check_disk()
        assert "error" in result["status"]


class TestCheckLlm:
    def test_no_deps_in_state(self) -> None:
        request = MagicMock(spec=Request)
        request.app.state.deps = None
        result = _check_llm(request)
        assert result["status"] == "not_wired"

    def test_deps_without_resolve(self) -> None:
        request = MagicMock(spec=Request)
        request.app.state.deps = MagicMock()
        del request.app.state.deps.resolve
        result = _check_llm(request)
        assert result["status"] == "not_wired"

    def test_deps_with_resolve_success(self) -> None:
        request = MagicMock(spec=Request)
        deps = MagicMock()
        deps.resolve.return_value = MagicMock()
        request.app.state.deps = deps
        result = _check_llm(request)
        assert result["status"] == "ok"
