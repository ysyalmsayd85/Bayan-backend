"""Regression tests for F-04 — POST /auth/otp/send no longer returns 503.

The handler previously executed ``container = Depends(get_container)`` inside
the function body.  Calling ``Depends(...)`` just builds a ``Depends`` marker
object (it is only meaningful as a signature default), so ``resolve_dep`` got a
container with no ``resolve()`` method and every request to /auth/otp/send
failed with 503.  The container must be injected through the handler signature.
"""

from __future__ import annotations

import importlib
import inspect
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.ports.repositories.user_repo import UserRepo
from application.use_cases.auth.send_otp_login_uc import SendOtpLoginOutput
from domain.entities.user import User
from domain.value_objects.user_status import UserStatus
from presentation.api.routers.auth_router import get_container, get_jwt_port, get_send_otp_login_use_case, send_otp
from shared.ids import mk_tenant_id, mk_user_id
from shared.result import Ok

# `presentation.api.routers.auth_router` is shadowed by the APIRouter object
# re-exported in ``routers/__init__``, so import the real submodule explicitly.
auth_router_module = importlib.import_module("presentation.api.routers.auth_router")
auth_router = auth_router_module.router

USER_ID = "00000000-0000-4000-8000-000000000001"


class TestSendOtpSignature:
    def test_container_is_injected_from_signature(self) -> None:
        """The F-04 bug: container was built via Depends() inside the body."""
        params = inspect.signature(send_otp).parameters
        assert "container" in params
        default = params["container"].default
        assert getattr(default, "dependency", None) is get_container


class TestSendOtpEndpoint:
    def test_send_otp_returns_200_with_valid_challenge_token(self, monkeypatch) -> None:
        async def noop_rate_limit(request, endpoint) -> None:
            return None

        monkeypatch.setattr(auth_router_module, "check_auth_rate_limit", noop_rate_limit)

        claims = SimpleNamespace(sub=USER_ID)
        fake_jwt = AsyncMock()
        fake_jwt.verify_challenge_token.return_value = claims

        user = User(
            tenant_id=mk_tenant_id(),
            id=mk_user_id(USER_ID),
            display_name="OTP User",
            email="otp@example.com",
            email_verified=True,
            status=UserStatus.ACTIVE,
        )
        fake_user_repo = AsyncMock()
        fake_user_repo.get_by_id.return_value = Ok(user)

        class FakeContainer:
            def resolve(self, key):
                if key is UserRepo or str(key) == str(UserRepo):
                    return fake_user_repo
                raise KeyError(f"No such dependency: {key!r}")

        fake_uc = AsyncMock()
        fake_uc.return_value = Ok(SendOtpLoginOutput(message="OTP sent to email", expires_in=300))

        app = FastAPI()
        app.include_router(auth_router)
        app.dependency_overrides[get_container] = lambda: FakeContainer()
        app.dependency_overrides[get_jwt_port] = lambda: fake_jwt
        app.dependency_overrides[get_send_otp_login_use_case] = lambda: fake_uc

        client = TestClient(app)
        resp = client.post(
            "/auth/otp/send",
            json={"challenge_token": "valid-challenge-token"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["message"] == "OTP sent to email"
        assert resp.json()["expires_in"] == 300
        fake_uc.assert_awaited_once()
