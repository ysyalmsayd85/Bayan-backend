"""Tests for presentation/api/rbac_deps.py — RBAC FastAPI dependencies.

BAYAN AUTH MIGRATION — Phase 12
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from presentation.api.rbac_deps import require_permission
from shared.ids import UserId
from shared.result import Ok


class TestRequirePermission:
    """Tests for require_permission dependency factory."""

    @pytest.fixture
    def mock_role_repo(self) -> MagicMock:
        repo = MagicMock()
        repo.get_user_permissions = AsyncMock()
        return repo

    async def test_user_has_permission(self, mock_role_repo: MagicMock) -> None:
        mock_role_repo.get_user_permissions.return_value = Ok(["book.search", "book.read"])
        dependency = require_permission("book.read")
        await dependency(current_user=UserId("1"), role_repo=mock_role_repo)

    async def test_user_missing_permission_403(self, mock_role_repo: MagicMock) -> None:
        mock_role_repo.get_user_permissions.return_value = Ok(["book.search"])
        dependency = require_permission("book.delete")
        with pytest.raises(HTTPException) as exc:
            await dependency(current_user=UserId("1"), role_repo=mock_role_repo)
        assert exc.value.status_code == 403

    async def test_empty_permissions_403(self, mock_role_repo: MagicMock) -> None:
        mock_role_repo.get_user_permissions.return_value = Ok([])
        dependency = require_permission("admin.access")
        with pytest.raises(HTTPException):
            await dependency(current_user=UserId("1"), role_repo=mock_role_repo)

    async def test_returns_dependency_function(self) -> None:
        dep = require_permission("book.read")
        assert callable(dep)
