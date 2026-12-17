"""Endpoint-level F6 rate-limit tests (BAYAN_BACKEND_FIX_PLAN Phase 3.2).

Hammers each auth endpoint that was previously unthrottled and asserts 429 on
bucket exhaustion; asserts different buckets don't interfere; and covers the
per-email (resend-verification), per-user (link-email / export-data) and
per-session (refresh) subject buckets on top of the always-on per-IP bucket.
"""

from __future__ import annotations

import base64
import importlib
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from application.ports.repositories.audit_repo import AuditRepo
from application.ports.repositories.session_repo import SessionRepo
from application.ports.repositories.user_repo import UserRepo
from application.use_cases.auth.link_email_uc import LinkEmailOutput
from application.use_cases.auth.refresh_session_use_case import RefreshSessionOutput
from application.use_cases.auth.send_verification_email_uc import SendVerificationEmailOutput
from config.auth_settings import get_auth_settings
from shared.result import Ok

# ``presentation.api.routers.auth_router`` is shadowed by the APIRouter object
# re-exported in ``routers/__init__``, so import the real submodule explicitly.
auth_router_module = importlib.import_module("presentation.api.routers.auth_router")
auth_router = auth_router_module.router
limiter_module = importlib.import_module("presentation.api.auth_rate_limiter")

TEST_USER = "00000000-0000-4000-8000-000000000001"


def _jwt(payload: dict[str, object]) -> str:
    """Build an (unverified) JWT-shaped token carrying *payload*.

    Sufficient for buckets that key on the payload only — the use cases verify.
    """

    def enc(obj: object) -> str:
        raw = json.dumps(obj, separators=(",", ":")).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    return f"{enc({'alg': 'HS256', 'typ': 'JWT'})}.{enc(payload)}.sig"


class _IPSource:
    """Mutable client-IP source, patched in place of ``limiter_module._client_ip``."""

    current = "10.0.0.1"


class _FakeContainer:
    """Resolve the three repos the export-data handler needs."""

    def __init__(self, user_repo: AsyncMock, session_repo: AsyncMock, audit_repo: AsyncMock) -> None:
        self._user_repo = user_repo
        self._session_repo = session_repo
        self._audit_repo = audit_repo

    def resolve(self, key: object) -> object:
        if key is UserRepo or str(key) == str(UserRepo):
            return self._user_repo
        if key is SessionRepo or str(key) == str(SessionRepo):
            return self._session_repo
        if key is AuditRepo or str(key) == str(AuditRepo):
            return self._audit_repo
        raise KeyError(f"No such dependency: {key!r}")


@pytest.fixture(autouse=True)
def _fresh_limiter_store(monkeypatch: pytest.MonkeyPatch) -> None:
    """Isolate the in-memory sliding window per test."""
    monkeypatch.setattr(limiter_module, "_AUTH_MEM_STORE", limiter_module._MemoryStore())


@pytest.fixture
def client_ip_source() -> _IPSource:
    return _IPSource()


@pytest.fixture
def client_ip(monkeypatch: pytest.MonkeyPatch, client_ip_source: _IPSource) -> _IPSource:
    monkeypatch.setattr(limiter_module, "_client_ip", lambda _req: client_ip_source.current)
    return client_ip_source


@pytest.fixture
def container(
    user_repo: AsyncMock,
    session_repo: AsyncMock,
    audit_repo: AsyncMock,
) -> _FakeContainer:
    return _FakeContainer(user_repo, session_repo, audit_repo)


@pytest.fixture
def user_repo() -> AsyncMock:
    repo = AsyncMock()
    repo.get_by_id.return_value = Ok(
        SimpleNamespace(email="u@example.com", display_name="User", language="ar", created_at=None, tenant_id=None)
    )
    return repo


@pytest.fixture
def session_repo() -> AsyncMock:
    repo = AsyncMock()
    repo.get_active_by_user_id.return_value = Ok([])
    return repo


@pytest.fixture
def audit_repo() -> AsyncMock:
    repo = AsyncMock()
    repo.get_events_by_actor.return_value = Ok(([], 0))
    return repo


def _dummy_request() -> SimpleNamespace:
    """Minimal stand-in for the real ``Request`` used by the limiter internals."""
    return SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(redis=None)),
        headers={},
        client=SimpleNamespace(host="10.7.7.7"),
    )


def _build_app(overrides: dict[object, object], container: _FakeContainer | None = None) -> FastAPI:
    app = FastAPI()
    app.include_router(auth_router)
    app.dependency_overrides[auth_router_module.get_container] = lambda: (
        container or _FakeContainer(AsyncMock(), AsyncMock(), AsyncMock())
    )
    for dep, value in overrides.items():
        app.dependency_overrides[dep] = value
    return app


def _issue(
    client: TestClient,
    url: str,
    json: dict[str, object] | None = None,
    headers: dict[str, str] | None = None,
) -> int:
    return client.post(url, json=json or {}, headers=headers).status_code


def _assert_429(
    client: TestClient,
    url: str,
    json: dict[str, object] | None = None,
    headers: dict[str, str] | None = None,
) -> None:
    resp = client.post(url, json=json or {}, headers=headers)
    assert resp.status_code == 429, resp.text
    assert resp.headers.get("retry-after") is not None


class TestTelegramLoginBucket:
    def test_exhausts_and_isolated_from_google_bucket(self, container: _FakeContainer) -> None:
        uc = AsyncMock()
        uc.return_value = Ok(
            SimpleNamespace(
                access_token="a",
                refresh_token="r",
                user_id=TEST_USER,
                expires_in=300,
                tenant_id=None,
                is_new_user=False,
            )
        )
        client = TestClient(_build_app({auth_router_module.get_login_with_telegram_use_case: lambda: uc}, container))
        body = {"auth_data": {"id": "1"}}

        for _ in range(10):
            assert _issue(client, "/auth/telegram", body) == 200

        _assert_429(client, "/auth/telegram", body)

        # Different bucket (google-login) is untouched.
        google_uc = AsyncMock()
        google_uc.return_value = uc.return_value
        google_client = TestClient(
            _build_app({auth_router_module.get_login_with_google_use_case: lambda: google_uc}, container)
        )
        assert _issue(google_client, "/auth/google", {"id_token": "tok"}) == 200


class TestGoogleLoginBucket:
    def test_exhausts(self, container: _FakeContainer) -> None:
        uc = AsyncMock()
        uc.return_value = Ok(
            SimpleNamespace(
                access_token="a",
                refresh_token="r",
                user_id=TEST_USER,
                expires_in=300,
                tenant_id=None,
                is_new_user=False,
            )
        )
        client = TestClient(_build_app({auth_router_module.get_login_with_google_use_case: lambda: uc}, container))

        for _ in range(10):
            assert _issue(client, "/auth/google", {"id_token": "tok"}) == 200

        _assert_429(client, "/auth/google", {"id_token": "tok"})


class TestRefreshBucket:
    def test_lenient_exhaustion_and_per_session_isolation(
        self, container: _FakeContainer, client_ip: _IPSource
    ) -> None:
        refresh_uc = AsyncMock()
        refresh_uc.return_value = Ok(
            RefreshSessionOutput(
                user_id=TEST_USER,
                access_token="a",
                refresh_token="r",
                expires_in=300,
                tenant_id="00000000000000000000000000000000",
            )
        )
        app = _build_app({auth_router_module.get_refresh_session_use_case: lambda: refresh_uc}, container)
        client = TestClient(app)

        token_a = _jwt({"sid": "sess-a"})
        headers = {"Origin": "http://localhost:3000"}
        for _ in range(60):
            assert _issue(client, "/auth/refresh", {"refresh_token": token_a}, headers=headers) == 200

        _assert_429(client, "/auth/refresh", {"refresh_token": token_a}, headers=headers)
        assert refresh_uc.await_count == 60  # rate limited before the use case

        # A different session (fresh subject + fresh IP) is unaffected.
        client_ip.current = "10.0.0.2"
        assert _issue(client, "/auth/refresh", {"refresh_token": _jwt({"sid": "sess-b"})}, headers=headers) == 200

    def test_malformed_token_still_limited_by_ip(self, container: _FakeContainer) -> None:
        refresh_uc = AsyncMock()
        refresh_uc.return_value = Ok(
            RefreshSessionOutput(
                user_id=TEST_USER,
                access_token="a",
                refresh_token="r",
                expires_in=300,
                tenant_id="00000000000000000000000000000000",
            )
        )
        client = TestClient(
            _build_app({auth_router_module.get_refresh_session_use_case: lambda: refresh_uc}, container)
        )

        headers = {"Origin": "http://localhost:3000"}
        for _ in range(60):
            assert _issue(client, "/auth/refresh", {"refresh_token": "garbage"}, headers=headers) == 200

        _assert_429(client, "/auth/refresh", {"refresh_token": "garbage"}, headers=headers)


class TestResendVerificationBucket:
    def test_per_email_exhaustion(self, container: _FakeContainer) -> None:
        uc = AsyncMock()
        uc.return_value = Ok(SendVerificationEmailOutput(message="sent"))
        client = TestClient(_build_app({auth_router_module.get_resend_verification_use_case: lambda: uc}, container))

        for _ in range(3):
            assert _issue(client, "/auth/resend-verification", {"email": "a@example.com"}) == 200

        _assert_429(client, "/auth/resend-verification", {"email": "a@example.com"})

    def test_other_email_unaffected_on_fresh_ip(self, container: _FakeContainer, client_ip: _IPSource) -> None:
        uc = AsyncMock()
        uc.return_value = Ok(SendVerificationEmailOutput(message="sent"))
        client = TestClient(_build_app({auth_router_module.get_resend_verification_use_case: lambda: uc}, container))

        client_ip.current = "10.0.0.10"
        for _ in range(3):
            assert _issue(client, "/auth/resend-verification", {"email": "a@example.com"}) == 200
        _assert_429(client, "/auth/resend-verification", {"email": "a@example.com"})

        # Same strictness keyed per-email: a different email is not throttled.
        client_ip.current = "10.0.0.11"
        for _ in range(3):
            assert _issue(client, "/auth/resend-verification", {"email": "b@example.com"}) == 200
        _assert_429(client, "/auth/resend-verification", {"email": "b@example.com"})


class TestLinkEmailBucket:
    def test_per_user_exhaustion(self, container: _FakeContainer) -> None:
        uc = AsyncMock()
        uc.return_value = Ok(LinkEmailOutput(user_id=TEST_USER, message="linked"))
        client = TestClient(
            _build_app(
                {
                    auth_router_module.get_link_email_use_case: lambda: uc,
                    auth_router_module.get_current_user: lambda: TEST_USER,
                },
                container,
            )
        )
        body = {"email": "a@example.com", "password": "secret1234"}

        for _ in range(5):
            assert _issue(client, "/auth/link-email", body) == 200

        _assert_429(client, "/auth/link-email", body)

    def test_other_user_unaffected_on_fresh_ip(self, container: _FakeContainer, client_ip: _IPSource) -> None:
        uc = AsyncMock()
        uc.return_value = Ok(LinkEmailOutput(user_id=TEST_USER, message="linked"))
        app = _build_app({auth_router_module.get_link_email_use_case: lambda: uc}, container)

        client_ip.current = "10.0.0.20"
        app.dependency_overrides[auth_router_module.get_current_user] = lambda: "user-a"
        client = TestClient(app)
        for _ in range(5):
            assert _issue(client, "/auth/link-email", {"email": "a@example.com", "password": "secret1234"}) == 200
        _assert_429(client, "/auth/link-email", {"email": "a@example.com", "password": "secret1234"})

        client_ip.current = "10.0.0.21"
        app.dependency_overrides[auth_router_module.get_current_user] = lambda: "user-b"
        assert _issue(client, "/auth/link-email", {"email": "a@example.com", "password": "secret1234"}) == 200


class TestExportDataBucket:
    def test_per_user_exhaustion(
        self,
        user_repo: AsyncMock,
        session_repo: AsyncMock,
        audit_repo: AsyncMock,
    ) -> None:
        client = TestClient(
            _build_app(
                {auth_router_module.get_current_user: lambda: TEST_USER},
                _FakeContainer(user_repo, session_repo, audit_repo),
            )
        )

        for _ in range(3):
            assert _issue(client, "/auth/export-data") == 200

        _assert_429(client, "/auth/export-data")


class TestSubjectGranularityWhiteBox:
    async def test_subject_keys_are_per_subject_same_ip(
        self, monkeypatch: pytest.MonkeyPatch, client_ip: _IPSource
    ) -> None:
        captured: list[tuple[str, int, int]] = []

        async def fake_enforce(_request, key: str, max_attempts: int, window: int) -> None:
            captured.append((key, max_attempts, window))

        monkeypatch.setattr(limiter_module, "_enforce_key", fake_enforce)
        request = _dummy_request()

        client_ip.current = "10.9.9.9"
        await limiter_module.check_auth_rate_limit(request, "refresh", subject="sess-1")
        await limiter_module.check_auth_rate_limit(request, "refresh", subject="sess-2")

        assert len(captured) == 4
        ip_a, sub_a, ip_b, sub_b = captured
        assert ip_a[0].endswith(":sub:") is False and ip_b[0].endswith(":sub:") is False
        assert sub_a[0].endswith(":sub:sess-1")
        assert sub_b[0].endswith(":sub:sess-2")
        # Same endpoint + same IP → identical IP keys; different subject keys.
        ip_key_a = ip_a[0][: ip_a[0].rfind(":ip:")]
        ip_key_b = ip_b[0][: ip_b[0].rfind(":ip:")]
        assert ip_key_a == ip_key_b
        assert sub_a[0].split(":sub:")[0] == sub_b[0].split(":sub:")[0]

    async def test_exhaustion_raises_429(self, client_ip: _IPSource) -> None:
        request = _dummy_request()
        with pytest.raises(HTTPException) as exc_info:
            for _ in range(6):
                await limiter_module.check_auth_rate_limit(request, "link-email", subject=f"user-{_}")
        assert exc_info.value.status_code == 429
        assert exc_info.value.headers["Retry-After"] == "3600"

    async def test_different_buckets_never_share_keys(self) -> None:
        request = _dummy_request()
        with pytest.raises(HTTPException):
            for _ in range(11):
                await limiter_module.check_auth_rate_limit(request, "telegram-login")
        # google-login bucket untouched on the same IP.
        await limiter_module.check_auth_rate_limit(request, "google-login")

    async def test_different_subjects_do_not_share_the_ip_bucket(self) -> None:
        request = _dummy_request()
        # Distinct subjects on the same IP each consume the IP budget; a 4th
        # request exceeds the per-IP limit of 3 for resend-verification.
        for _ in range(3):
            await limiter_module.check_auth_rate_limit(request, "resend-verification", subject=f"m{_}@x.io")
        with pytest.raises(HTTPException):
            await limiter_module.check_auth_rate_limit(request, "resend-verification", subject="fresh@x.io")


class TestRefreshSessionSubject:
    def test_extracts_sid(self) -> None:
        assert limiter_module.refresh_session_subject(_jwt({"sid": "sess-x"})) == "sess-x"

    def test_falls_back_to_sub(self) -> None:
        assert limiter_module.refresh_session_subject(_jwt({"sub": "u1"})) == "u1"

    def test_payload_without_claims_yields_none(self) -> None:
        assert limiter_module.refresh_session_subject(_jwt({"alg": "none"})) is None

    def test_garbage_yields_none(self) -> None:
        assert limiter_module.refresh_session_subject("not-a-jwt") is None
        assert limiter_module.refresh_session_subject("") is None


class TestRegisterLimitIsConfigurable:
    """F-7: the register budget must come from AuthSettings, not a literal.

    It used to be a hardcoded ``(3, 3600)``, which capped a single E2E run at
    three accounts per IP per hour and could only be changed by editing source.
    """

    def test_defaults_keep_the_secure_limit(self) -> None:
        settings = get_auth_settings()
        assert settings.AUTH_REGISTER_RATE_LIMIT_ATTEMPTS == 3
        assert settings.AUTH_REGISTER_RATE_LIMIT_WINDOW_MINUTES == 60

    @pytest.mark.parametrize(
        ("endpoint", "attempts_var", "window_var"),
        [
            ("register", "AUTH_REGISTER_RATE_LIMIT_ATTEMPTS", "AUTH_REGISTER_RATE_LIMIT_WINDOW_MINUTES"),
            ("2fa", "AUTH_2FA_RATE_LIMIT_ATTEMPTS", "AUTH_2FA_RATE_LIMIT_WINDOW_MINUTES"),
        ],
    )
    def test_limit_follows_the_configured_value(
        self,
        endpoint: str,
        attempts_var: str,
        window_var: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A non-default budget must reach the limit table.

        Asserting only that the table matches the defaults would pass even with
        the old literals, because the default windows happen to serialise to
        the same second counts. Relaxing the values to something impossible as
        literals is what gives this test teeth.
        """
        monkeypatch.setenv(attempts_var, "37")
        monkeypatch.setenv(window_var, "2")
        # get_auth_settings is an lru_cache singleton, so it has to be cleared
        # as well as the limiter module reloaded.
        get_auth_settings.cache_clear()
        reloaded = importlib.reload(limiter_module)
        try:
            assert reloaded._AUTH_LIMITS[endpoint] == (37, 120)
        finally:
            monkeypatch.undo()
            get_auth_settings.cache_clear()
            importlib.reload(limiter_module)

    def test_2fa_defaults_keep_the_secure_limit(self) -> None:
        settings = get_auth_settings()
        assert settings.AUTH_2FA_RATE_LIMIT_ATTEMPTS == 5
        assert settings.AUTH_2FA_RATE_LIMIT_WINDOW_MINUTES == 15
