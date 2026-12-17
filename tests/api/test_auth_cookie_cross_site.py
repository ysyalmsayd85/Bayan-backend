from __future__ import annotations

import importlib
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from config.settings import get_settings
from shared.result import Ok

auth_router_module = importlib.import_module("presentation.api.routers.auth_router")
auth_router = auth_router_module.router
auth_deps_module = importlib.import_module("presentation.api.auth_deps")


def _token_out(**overrides):
    base = dict(
        access_token="access.jwt",
        refresh_token="refresh.jwt",
        user_id="00000000-0000-4000-8000-000000000001",
        expires_in=900,
        tenant_id="tenant-1",
        is_new_user=False,
        requires_2fa=False,
        challenge_token="",
    )
    base.update(overrides)
    return SimpleNamespace(**base)


@pytest.fixture(autouse=True)
def _reset_settings(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("CORS_ORIGINS", "https://frontend.example.com")
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("COOKIE_SECURE", "true")
    monkeypatch.setenv("AUTH_COOKIE_SAMESITE", "none")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _build_app(overrides: dict[object, object]) -> FastAPI:
    app = FastAPI()
    app.include_router(auth_router)
    for dep, val in overrides.items():
        app.dependency_overrides[dep] = val
    return app


def _cookie_header(response) -> str:
    return "; ".join(response.headers.get_list("set-cookie"))


def test_google_login_issues_cross_site_refresh_cookie() -> None:
    uc = AsyncMock()
    uc.return_value = Ok(_token_out())
    client = TestClient(_build_app({auth_router_module.get_login_with_google_use_case: lambda: uc}))
    resp = client.post("/auth/google", json={"id_token": "gid"})
    assert resp.status_code == 200
    cookies = _cookie_header(resp)
    assert "bayan_refresh=refresh.jwt" in cookies
    assert "HttpOnly" in cookies
    assert "Secure" in cookies
    assert "samesite=none" in cookies.lower()
    assert "Path=/" in cookies
    assert "Max-Age=2592000" in cookies
    assert resp.headers["cache-control"] == "no-store"


def test_local_dev_cookie_config_allows_http_localhost(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.delenv("COOKIE_SECURE", raising=False)
    monkeypatch.setenv("AUTH_COOKIE_SAMESITE", "lax")
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:3000")
    get_settings.cache_clear()
    uc = AsyncMock()
    uc.return_value = Ok(_token_out())
    client = TestClient(_build_app({auth_router_module.get_login_with_telegram_use_case: lambda: uc}))
    resp = client.post("/auth/telegram", json={"auth_data": {"id": "1"}})
    assert resp.status_code == 200
    cookies = _cookie_header(resp).lower()
    assert "samesite=lax" in cookies
    assert "secure" not in cookies.split("bayan_refresh=")[1].split(";")[:4]  # not forced


def test_refresh_reads_cookie_when_body_missing() -> None:
    uc = AsyncMock()
    uc.return_value = Ok(_token_out())
    client = TestClient(_build_app({auth_router_module.get_refresh_session_use_case: lambda: uc}))
    resp = client.post(
        "/auth/refresh",
        json={},
        headers={"Origin": "https://frontend.example.com"},
        cookies={"bayan_refresh": "cookie-refresh"},
    )
    assert resp.status_code == 200
    assert uc.await_args.args[0].refresh_token == "cookie-refresh"
    assert resp.headers["cache-control"] == "no-store"


def test_refresh_rotation_issues_replacement_cookie() -> None:
    uc = AsyncMock()
    uc.return_value = Ok(_token_out(refresh_token="rotated.jwt"))
    client = TestClient(_build_app({auth_router_module.get_refresh_session_use_case: lambda: uc}))
    resp = client.post(
        "/auth/refresh",
        json={"refresh_token": "old.jwt"},
        headers={"Origin": "https://frontend.example.com"},
    )
    assert resp.status_code == 200
    assert "bayan_refresh=rotated.jwt" in _cookie_header(resp)


def test_logout_clears_cookie_with_matching_attributes() -> None:
    logout_uc = AsyncMock()
    logout_uc.return_value = Ok(SimpleNamespace(was_revoked=True))
    client = TestClient(
        _build_app(
            {
                auth_router_module.get_logout_use_case: lambda: logout_uc,
                auth_deps_module.get_current_user: lambda: "00000000-0000-4000-8000-000000000001",
            }
        )
    )
    resp = client.post(
        "/auth/logout",
        headers={"Authorization": "Bearer access", "Origin": "https://frontend.example.com"},
        cookies={"bayan_refresh": "cookie-refresh"},
    )
    assert resp.status_code == 200
    cookies = _cookie_header(resp).lower()
    assert "bayan_refresh=" in cookies
    assert "max-age=0" in cookies
    assert "path=/" in cookies
    assert "samesite=none" in cookies
    assert "secure" in cookies
    assert resp.headers["cache-control"] == "no-store"


def test_refresh_rejects_untrusted_origin_when_cookie_auth() -> None:
    uc = AsyncMock()
    uc.return_value = Ok(_token_out())
    client = TestClient(_build_app({auth_router_module.get_refresh_session_use_case: lambda: uc}))
    resp = client.post(
        "/auth/refresh",
        json={},
        headers={"Origin": "https://evil.example.com"},
        cookies={"bayan_refresh": "cookie-refresh"},
    )
    assert resp.status_code == 403
    uc.assert_not_awaited()


def test_refresh_rejects_missing_origin_when_cookie_auth() -> None:
    uc = AsyncMock()
    uc.return_value = Ok(_token_out())
    client = TestClient(_build_app({auth_router_module.get_refresh_session_use_case: lambda: uc}))
    resp = client.post("/auth/refresh", json={}, cookies={"bayan_refresh": "cookie-refresh"})
    assert resp.status_code == 403
    uc.assert_not_awaited()


def test_refresh_accepts_trusted_origin_when_cookie_auth() -> None:
    uc = AsyncMock()
    uc.return_value = Ok(_token_out())
    client = TestClient(_build_app({auth_router_module.get_refresh_session_use_case: lambda: uc}))
    resp = client.post(
        "/auth/refresh",
        json={},
        headers={"Origin": "https://frontend.example.com"},
        cookies={"bayan_refresh": "cookie-refresh"},
    )
    assert resp.status_code == 200


def test_logout_rejects_untrusted_origin_when_cookie_auth() -> None:
    logout_uc = AsyncMock()
    logout_uc.return_value = Ok(SimpleNamespace(was_revoked=True))
    client = TestClient(
        _build_app(
            {
                auth_router_module.get_logout_use_case: lambda: logout_uc,
                auth_deps_module.get_current_user: lambda: "00000000-0000-4000-8000-000000000001",
            }
        )
    )
    resp = client.post(
        "/auth/logout",
        headers={"Authorization": "Bearer access", "Origin": "https://evil.example.com"},
        cookies={"bayan_refresh": "cookie-refresh"},
    )
    assert resp.status_code == 403
    logout_uc.assert_not_awaited()


def test_password_login_sets_no_store() -> None:
    uc = AsyncMock()
    uc.return_value = Ok(_token_out())
    client = TestClient(_build_app({auth_router_module.get_login_with_password_use_case: lambda: uc}))
    resp = client.post("/auth/login", json={"email": "a@example.com", "password": "secret123"})
    assert resp.status_code == 200
    assert resp.headers["cache-control"] == "no-store"
    assert "bayan_refresh=" in _cookie_header(resp)


def test_refresh_rejects_missing_cookie_and_body() -> None:
    uc = AsyncMock()
    client = TestClient(_build_app({auth_router_module.get_refresh_session_use_case: lambda: uc}))
    resp = client.post(
        "/auth/refresh",
        json={},
        headers={"Origin": "https://frontend.example.com"},
    )
    assert resp.status_code == 401
    uc.assert_not_awaited()


def test_cors_preflight_allows_exact_origin_with_credentials() -> None:
    app = _build_app({})
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_settings().cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"],
        allow_headers=["Accept", "Authorization", "Content-Type"],
    )
    client = TestClient(app)
    resp = client.options(
        "/auth/refresh",
        headers={
            "Origin": "https://frontend.example.com",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,authorization",
        },
    )
    assert resp.status_code == 200
    assert resp.headers["access-control-allow-origin"] == "https://frontend.example.com"
    assert resp.headers["access-control-allow-credentials"] == "true"
    assert "POST" in resp.headers["access-control-allow-methods"]
    assert resp.headers["access-control-allow-origin"] != "*"
