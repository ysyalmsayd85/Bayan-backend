"""CORS preflight regression tests.

Production login failed with a browser "no response from server" screen because
``OPTIONS /api/v1/auth/refresh`` (and ``/auth/google``) returned 400.  The
allowlist was empty because operators set the documented ``CORS_ORIGINS`` env
var while the settings field only honoured the legacy ``API_CORS_ORIGINS``
alias.  These tests pin the allowed and denied preflight paths.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from config.settings import get_settings
from presentation.api.app import create_app


@pytest.fixture(autouse=True)
def _reset_settings_cache() -> None:
    """Keep the process-wide settings singleton from leaking across tests."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _client(monkeypatch: pytest.MonkeyPatch, cors_origins: str) -> TestClient:
    monkeypatch.delenv("API_CORS_ORIGINS", raising=False)
    monkeypatch.setenv("CORS_ORIGINS", cors_origins)
    get_settings.cache_clear()
    return TestClient(create_app(), raise_server_exceptions=False)


def test_configured_origin_preflight_is_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, "https://app.example.com")
    resp = client.options(
        "/api/v1/auth/refresh",
        headers={
            "Origin": "https://app.example.com",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert resp.status_code == 200
    assert resp.headers["access-control-allow-origin"] == "https://app.example.com"


def test_unspecified_origin_preflight_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, "https://app.example.com")
    resp = client.options(
        "/api/v1/auth/refresh",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert resp.status_code == 400
    assert "access-control-allow-origin" not in resp.headers


def test_application_headers_are_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tenant/correlation/idempotency headers must survive preflight."""
    client = _client(monkeypatch, "https://app.example.com")
    resp = client.options(
        "/api/v1/auth/refresh",
        headers={
            "Origin": "https://app.example.com",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "x-tenant-id,x-correlation-id,idempotency-key",
        },
    )
    assert resp.status_code == 200
    allowed = resp.headers.get("access-control-allow-headers", "").lower()
    for header in ("x-tenant-id", "x-correlation-id", "idempotency-key"):
        assert header in allowed
