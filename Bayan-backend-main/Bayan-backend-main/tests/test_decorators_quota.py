"""Tests for application/use_cases/decorators.py."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from application.use_cases.decorators import (
    enforce_quota,
    set_cache_port,
    set_tenant_cache_ttl,
)
from shared.result import Ok


class TestSetCachePort:
    def test_set_and_clear(self) -> None:
        set_cache_port(MagicMock())
        set_cache_port(None)

    def test_set_ttl(self) -> None:
        set_tenant_cache_ttl(120)

    def test_set_ttl_raises_on_invalid(self) -> None:
        import pytest

        with pytest.raises(ValueError):
            set_tenant_cache_ttl(0)
        with pytest.raises(ValueError):
            set_tenant_cache_ttl(-1)


class TestEnforceQuota:
    async def test_skips_when_no_tenant_context(self) -> None:
        mock_execute = AsyncMock(return_value=Ok("done"))

        class FakeUseCase:
            __call__ = mock_execute

        decorated = enforce_quota("books_stored", "max_books")(FakeUseCase)
        instance = decorated()
        result = await instance("input")
        mock_execute.assert_called_once_with(instance, "input")
        assert result == Ok("done")

    @patch("application.use_cases.decorators.TenantContext.get", return_value="00000000000000000000000000000001")
    async def test_skips_for_default_tenant(self, mock_context) -> None:
        mock_execute = AsyncMock(return_value=Ok("done"))

        class FakeUseCase:
            __call__ = mock_execute

        decorated = enforce_quota("books_stored", "max_books")(FakeUseCase)
        instance = decorated()
        result = await instance("input")
        mock_execute.assert_called_once()
        assert result == Ok("done")

    @patch("application.use_cases.decorators.TenantContext.get", return_value="some-tenant-id")
    async def test_skips_when_no_quota_port(self, mock_context) -> None:
        mock_execute = AsyncMock(return_value=Ok("done"))

        class FakeUseCase:
            __call__ = mock_execute

        decorated = enforce_quota("books_stored", "max_books")(FakeUseCase)
        instance = decorated()
        result = await instance("input")
        mock_execute.assert_called_once()
        assert result == Ok("done")

    @patch("application.use_cases.decorators.TenantContext.get", return_value="some-tenant-id")
    async def test_no_execute_method_raises(self, mock_context) -> None:
        class FakeUseCase:
            pass

        with pytest.raises(TypeError, match="no '__call__' method"):
            enforce_quota("m", "m")(FakeUseCase)
