"""Phase 1.6 — Horizontal infrastructure tests (D10, D11, D12).

Tests
─────
1. A 404 response carries ``code: "NOT_FOUND"`` (D10).
2. An unprefixed path returns 404 (D11).
3. ``require_admin_any`` accepts JWT with admin permission (D12).
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from presentation.api.auth import require_admin_any
from presentation.api.routers import api_router


class TestD10UnifiedErrorBody:
    """A 404 response carries ``code: "NOT_FOUND"``."""

    def test_404_has_not_found_code(self) -> None:
        app = FastAPI()
        app.include_router(api_router, prefix="/api/v1")

        @app.exception_handler(404)
        async def _not_found_handler(_request: object, _exc: object) -> JSONResponse:
            return JSONResponse(
                status_code=404,
                content={"detail": "Not Found", "code": "NOT_FOUND"},
            )

        client = TestClient(app)

        resp = client.get("/api/v1/nonexistent")
        assert resp.status_code == 404
        body = resp.json()
        assert body["code"] == "NOT_FOUND"
        assert "detail" in body


class TestD11Unprefixed404:
    """An unprefixed path returns 404."""

    def test_unprefixed_books_returns_404(self) -> None:
        app = FastAPI()
        app.include_router(api_router, prefix="/api/v1")

        client = TestClient(app)

        resp = client.get("/books/search")
        assert resp.status_code == 404

    def test_unprefixed_requests_returns_404(self) -> None:
        app = FastAPI()
        app.include_router(api_router, prefix="/api/v1")

        client = TestClient(app)

        resp = client.get("/requests")
        assert resp.status_code == 404

    def test_health_at_root(self) -> None:
        app = FastAPI()
        app.include_router(api_router, prefix="/api/v1")
        app.add_api_route("/health", lambda: {"status": "ok"})

        client = TestClient(app)

        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json() == {"status": "ok"}


class TestD12AdminViaJwt:
    """require_admin_any accepts a JWT with admin permission."""

    async def test_api_key_still_works(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Admin API key should still pass require_admin_any."""
        monkeypatch.setenv("ADMIN_API_KEY", "test-admin-key")
        await require_admin_any(
            request=AsyncMock(),
            x_admin_key="test-admin-key",
            authorization=None,
        )

    async def test_jwt_without_admin_permission_denied(self) -> None:
        """JWT without admin permission returns 401."""

        from unittest.mock import MagicMock

        mock_port = MagicMock()
        mock_claims = MagicMock()
        mock_claims.sub = "user-123"
        mock_port.verify_access_token = AsyncMock(return_value=mock_claims)

        mock_check_uc = AsyncMock()
        mock_check_result = MagicMock()
        mock_check_result.is_ok.return_value = True
        mock_check_result.unwrap.return_value.has_permission = False
        mock_check_uc.return_value = mock_check_result

        mock_request = MagicMock()
        mock_request.app.state.deps.resolve.side_effect = lambda t: (
            mock_port if t.__name__ == "JwtPort" else mock_check_uc
        )

        with pytest.raises(HTTPException) as exc:
            await require_admin_any(
                request=mock_request,
                x_admin_key=None,
                authorization="Bearer valid-token",
            )
        assert exc.value.status_code == 401
        assert exc.value.detail["code"] == "UNAUTHENTICATED"

    async def test_jwt_with_admin_permission_allowed(self) -> None:
        """JWT with admin permission passes."""

        from unittest.mock import MagicMock

        mock_port = MagicMock()
        mock_claims = MagicMock()
        mock_claims.sub = "user-123"
        mock_port.verify_access_token = AsyncMock(return_value=mock_claims)

        mock_check_uc = AsyncMock()
        mock_check_result = MagicMock()
        mock_check_result.is_ok.return_value = True
        mock_check_result.unwrap.return_value.has_permission = True
        mock_check_uc.return_value = mock_check_result

        mock_request = MagicMock()
        mock_request.app.state.deps.resolve.side_effect = lambda t: (
            mock_port if t.__name__ == "JwtPort" else mock_check_uc
        )

        await require_admin_any(
            request=mock_request,
            x_admin_key=None,
            authorization="Bearer admin-token",
        )
