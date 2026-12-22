from __future__ import annotations

import importlib
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from config.settings import get_settings
from shared.result import Ok

auth_router_module = importlib.import_module("presentation.api.routers.auth_router")
auth_router = auth_router_module.router


def _token_out(**overrides):
    base = dict(
        access_token="access.jwt",
        refresh_token="refresh.secret.jwt",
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
def _cookie_mode_settings(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("CORS_ORIGINS", "https://frontend.example.com")
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("COOKIE_SECURE", "true")
    monkeypatch.setenv("AUTH_COOKIE_SAMESITE", "none")
    monkeypatch.delenv("AUTH_EXPOSE_REFRESH_TOKEN_IN_BODY", raising=False)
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


def _jwt_port() -> AsyncMock:
    port = AsyncMock()
    port.verify_challenge_token.return_value = SimpleNamespace(sub="00000000-0000-4000-8000-000000000001")
    return port


@pytest.mark.parametrize(
    ("path", "payload", "dep_name", "response_model"),
    [
        (
            "/auth/login",
            {"email": "user@example.com", "password": "secret123"},
            "get_login_with_password_use_case",
            "TokenOut",
        ),
        ("/auth/telegram", {"auth_data": {"id": "1"}}, "get_login_with_telegram_use_case", "TokenOut"),
        ("/auth/google", {"id_token": "gid"}, "get_login_with_google_use_case", "TokenOut"),
        ("/auth/refresh", {}, "get_refresh_session_use_case", "TokenOut"),
        (
            "/auth/2fa",
            {"challenge_token": "challenge.jwt", "code": "123456"},
            "get_verify_2fa_login_use_case",
            "Auth2faOut",
        ),
        (
            "/auth/otp/verify",
            {"challenge_token": "challenge.jwt", "code": "123456"},
            "get_verify_otp_login_use_case",
            "VerifyOtpOut",
        ),
    ],
)
def test_cookie_mode_auth_endpoints_never_return_refresh_token_in_json(
    path: str, payload: dict, dep_name: str, response_model: str
) -> None:
    uc = AsyncMock()
    uc.return_value = Ok(_token_out())
    overrides: dict[object, object] = {getattr(auth_router_module, dep_name): lambda: uc}
    if path in {"/auth/2fa", "/auth/otp/verify"}:
        overrides[auth_router_module.get_jwt_port] = lambda: _jwt_port()
    client = TestClient(_build_app(overrides))
    headers = {"Origin": "https://frontend.example.com"} if path == "/auth/refresh" else {}
    cookies = {"bayan_refresh": "cookie-refresh"} if path == "/auth/refresh" else {}

    resp = client.post(path, json=payload, headers=headers, cookies=cookies)

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "refresh_token" not in body, f"{path} leaked refresh_token in JSON"
    assert body["access_token"] == "access.jwt"
    assert body["token_type"] == "bearer"
    cookie = _cookie_header(resp)
    assert "bayan_refresh=refresh.secret.jwt" in cookie
    assert "HttpOnly" in cookie
    assert "Secure" in cookie
    assert "samesite=none" in cookie.lower()
    assert resp.headers["cache-control"] == "no-store"
    assert '"refresh.secret.jwt"' not in resp.text


def test_cookie_mode_refresh_sends_no_token_in_body() -> None:
    uc = AsyncMock()
    uc.return_value = Ok(_token_out(refresh_token="rotated.jwt"))
    client = TestClient(_build_app({auth_router_module.get_refresh_session_use_case: lambda: uc}))
    resp = client.post(
        "/auth/refresh",
        json={},
        headers={"Origin": "https://frontend.example.com"},
        cookies={"bayan_refresh": "cookie-refresh"},
    )
    assert resp.status_code == 200
    assert uc.await_args.args[0].refresh_token == "cookie-refresh"
    assert "bayan_refresh=rotated.jwt" in _cookie_header(resp)


def test_logout_clears_refresh_cookie() -> None:
    logout_uc = AsyncMock()
    logout_uc.return_value = Ok(SimpleNamespace(was_revoked=True))
    from presentation.api import auth_deps
    from shared.ids import UserId

    client = TestClient(
        _build_app(
            {
                auth_router_module.get_logout_use_case: lambda: logout_uc,
                auth_deps.get_current_user: lambda: UserId("00000000-0000-4000-8000-000000000001"),
            }
        )
    )
    resp = client.post(
        "/auth/logout",
        json={},
        headers={
            "Origin": "https://frontend.example.com",
            "Authorization": "Bearer access.jwt",
        },
        cookies={"bayan_refresh": "cookie-refresh"},
    )
    assert resp.status_code == 200
    cookie = _cookie_header(resp).lower()
    assert "bayan_refresh=" in cookie
    assert "max-age=0" in cookie or "expires=" in cookie


def test_legacy_body_mode_explicit_opt_out_returns_refresh_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTH_EXPOSE_REFRESH_TOKEN_IN_BODY", "true")
    get_settings.cache_clear()
    uc = AsyncMock()
    uc.return_value = Ok(_token_out())
    client = TestClient(_build_app({auth_router_module.get_login_with_google_use_case: lambda: uc}))
    resp = client.post("/auth/google", json={"id_token": "gid"})
    assert resp.status_code == 200
    assert resp.json()["refresh_token"] == "refresh.secret.jwt"
    assert "bayan_refresh=refresh.secret.jwt" in _cookie_header(resp)
