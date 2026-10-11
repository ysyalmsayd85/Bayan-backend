"""R11 WS auth hardening — endpoint-level tests for websocket_router.py.

Covers the FIX PLAN §2.6 contract:
  * access token moves out of the URL into the first ``{"type":"auth"}`` frame
  * ``?token=`` in the URL is rejected
  * ``Origin`` allowlist enforced before auth (default-deny when absent)
  * auth frame must arrive within the 30 s grace
  * per-IP and per-user handshake budgets (fail-closed on Redis in prod)
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from application.ports.external.jwt_port import JwtPort
from shared.errors import TokenExpiredError, TokenInvalidError

ALLOWED_ORIGIN = "http://localhost:3000"
FORBIDDEN_ORIGIN = "https://evil.example.org"


class _FakeJwt:
    def __init__(self, *, error: Exception | None = None, sub: str = "user1") -> None:
        self.error = error
        self.sub = sub

    async def verify_access_token(self, token: str) -> SimpleNamespace:
        if self.error:
            raise self.error
        return SimpleNamespace(sub=self.sub)


class _FakeContainer:
    def __init__(self, jwt_port: _FakeJwt) -> None:
        self.jwt_port = jwt_port

    def resolve(self, port: object) -> object:
        if port is JwtPort:
            return self.jwt_port
        raise KeyError(port)


@pytest.fixture(autouse=True)
def _fresh_ws_budgets() -> None:
    """Clear the module-level WS connect memory buckets between tests."""
    from presentation.api import rate_limiter as rl

    rl._WS_MEM_STORE._buckets.clear()


def _ws_module():
    """Return the websocket_router module.

    ``from presentation.api.routers import websocket_router as wr`` is
    poisoned by __init__ rebinding the name to the raw APIRouter; the module
    path is the only reliable way to reach the real module object.
    """
    import importlib

    return importlib.import_module("presentation.api.routers.websocket_router")


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    wr = _ws_module()

    fake_settings = SimpleNamespace(cors_origins=[ALLOWED_ORIGIN])
    monkeypatch.setattr(wr, "get_settings", lambda: fake_settings)

    app = FastAPI()
    app.include_router(wr.router)
    app.state.deps = _FakeContainer(_FakeJwt())
    return app


class _CloseRaiser:
    """Wraps ``pytest.raises(WebSocketDisconnect)`` extraction of the close code."""

    def __init__(self, exc: BaseException) -> None:
        assert isinstance(exc, WebSocketDisconnect)
        self.code: int = exc.code
        self.reason: str = getattr(exc, "reason", "")


def _websocket_close(client: TestClient, url: str, headers: dict[str, str] | None = None) -> _CloseRaiser:
    """Open a WS connection, wait for the server to close it, return the code.

    The server may close the socket either at session ``__enter__`` (connection
    refused before ``accept`` — origin/token/IP-limit rejections) or after an
    accepted session (auth failures). Both surfaces raise ``WebSocketDisconnect``.
    """
    try:
        session = client.websocket_connect(url, headers=headers or {})
        with session as ws:
            with pytest.raises(WebSocketDisconnect) as exc_info:
                ws.receive_text()
            return _CloseRaiser(exc_info.value)
    except WebSocketDisconnect as exc:
        return _CloseRaiser(exc)


class TestR11AuthFrame:
    """The first client frame must authenticate the socket (no URL token)."""

    def test_authenticated_socket_can_exchange_messages(self, app: FastAPI) -> None:
        client = TestClient(app)
        with client.websocket_connect("/ws/user1", headers={"origin": ALLOWED_ORIGIN}) as ws:
            ws.send_json({"type": "auth", "token": "good"})
            ws.send_text("ping")
            assert ws.receive_text() == "pong"

    def test_invalid_token_closes_with_1008(self, app: FastAPI) -> None:
        app.state.deps = _FakeContainer(_FakeJwt(error=TokenInvalidError("bad token")))
        client = TestClient(app)
        with client.websocket_connect("/ws/user1", headers={"origin": ALLOWED_ORIGIN}) as ws:
            ws.send_json({"type": "auth", "token": "garbage"})
            with pytest.raises(WebSocketDisconnect) as exc_info:
                ws.receive_text()
        assert exc_info.value.code == 1008

    def test_expired_token_closes_with_1008(self, app: FastAPI) -> None:
        app.state.deps = _FakeContainer(_FakeJwt(error=TokenExpiredError("expired")))
        client = TestClient(app)
        with client.websocket_connect("/ws/user1", headers={"origin": ALLOWED_ORIGIN}) as ws:
            ws.send_json({"type": "auth", "token": "stale"})
            with pytest.raises(WebSocketDisconnect) as exc_info:
                ws.receive_text()
        assert exc_info.value.code == 1008

    def test_token_in_url_is_rejected(self, app: FastAPI) -> None:
        client = TestClient(app)
        close = _websocket_close(client, "/ws/user1?token=leaked", {"origin": ALLOWED_ORIGIN})
        assert close.code == 1008

    def test_missing_auth_frame_times_out(self, app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(_ws_module(), "_AUTH_FRAME_TIMEOUT_SECONDS", 0.1)
        client = TestClient(app)
        close = _websocket_close(client, "/ws/user1", {"origin": ALLOWED_ORIGIN})
        assert close.code == 1008

    def test_non_auth_first_frame_is_rejected(self, app: FastAPI) -> None:
        client = TestClient(app)
        with client.websocket_connect("/ws/user1", headers={"origin": ALLOWED_ORIGIN}) as ws:
            ws.send_json({"type": "ping"})
            with pytest.raises(WebSocketDisconnect) as exc_info:
                ws.receive_text()
        assert exc_info.value.code == 1008

    def test_malformed_first_frame_is_rejected(self, app: FastAPI) -> None:
        client = TestClient(app)
        with client.websocket_connect("/ws/user1", headers={"origin": ALLOWED_ORIGIN}) as ws:
            ws.send_text(json.dumps("not-an-object"))
            with pytest.raises(WebSocketDisconnect) as exc_info:
                ws.receive_text()
        assert exc_info.value.code == 1008

    def test_user_id_mismatch_closes(self, app: FastAPI) -> None:
        app.state.deps = _FakeContainer(_FakeJwt(sub="someone-else"))
        client = TestClient(app)
        with client.websocket_connect("/ws/user1", headers={"origin": ALLOWED_ORIGIN}) as ws:
            ws.send_json({"type": "auth", "token": "good"})
            with pytest.raises(WebSocketDisconnect) as exc_info:
                ws.receive_text()
        assert exc_info.value.code == 1008


class TestR11OriginCheck:
    """Cross-origin (or origin-less) socket setups are rejected before auth."""

    def test_allowed_origin_passes(self, app: FastAPI) -> None:
        client = TestClient(app)
        with client.websocket_connect("/ws/user1", headers={"origin": ALLOWED_ORIGIN}) as ws:
            ws.send_json({"type": "auth", "token": "good"})
            ws.send_text("ping")
            assert ws.receive_text() == "pong"

    def test_forbidden_origin_closes(self, app: FastAPI) -> None:
        client = TestClient(app)
        close = _websocket_close(client, "/ws/user1", {"origin": FORBIDDEN_ORIGIN})
        assert close.code == 1008

    def test_missing_origin_closes(self, app: FastAPI) -> None:
        client = TestClient(app)
        close = _websocket_close(client, "/ws/user1")
        assert close.code == 1008


class TestR11ConnectBudgets:
    """Per-IP and per-user handshake budgets reuse the rate_limiter stores."""

    def test_per_ip_burst_throttled(self, app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
        from presentation.api import rate_limiter as rl

        monkeypatch.setattr(rl, "_WS_CONNECT_IP_MAX", 1)
        client = TestClient(app)
        with client.websocket_connect("/ws/user1", headers={"origin": ALLOWED_ORIGIN}) as ws:
            ws.send_json({"type": "auth", "token": "good"})
            ws.send_text("ping")
            assert ws.receive_text() == "pong"
        # Same IP, second handshake within the window → budget exhausted.
        close = _websocket_close(client, "/ws/user2", {"origin": ALLOWED_ORIGIN})
        assert close.code == 1013

    def test_per_user_burst_throttled(self, app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
        from presentation.api import rate_limiter as rl

        monkeypatch.setattr(rl, "_WS_CONNECT_USER_MAX", 1)
        client = TestClient(app)
        with client.websocket_connect("/ws/user1", headers={"origin": ALLOWED_ORIGIN}) as ws:
            ws.send_json({"type": "auth", "token": "good"})
            ws.send_text("ping")
            assert ws.receive_text() == "pong"
        # The per-user budget is consumed after authentication, so the second
        # handshake must re-authenticate before it hits the 1013 rejection.
        with client.websocket_connect("/ws/user1", headers={"origin": ALLOWED_ORIGIN}) as ws:
            ws.send_json({"type": "auth", "token": "good"})
            with pytest.raises(WebSocketDisconnect) as exc_info:
                ws.receive_text()
        assert exc_info.value.code == 1013
