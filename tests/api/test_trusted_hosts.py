"""R9: TrustedHostMiddleware rejects forged/differing Host headers (400).

The middleware is added outermost in ``app.py`` and its allowlist comes from
``settings.trusted_hosts``: development/test accepts localhost + test hosts,
production accepts the RAILWAY_FRONTEND_URL hostname + ``*.railway.app`` and
operators may override everything via ``TRUSTED_HOSTS``.
"""

from fastapi.testclient import TestClient

from config.settings import Settings
from presentation.api.app import create_app


def _client() -> TestClient:
    return TestClient(create_app(), raise_server_exceptions=False)


class TestDevAllowlist:
    def test_default_testserver_host_is_allowed(self) -> None:
        assert _client().get("/health").status_code == 200

    def test_localhost_and_loopback_are_allowed(self) -> None:
        client = _client()
        for host in ("localhost", "127.0.0.1"):
            assert client.get("/health", headers={"host": host}).status_code == 200

    def test_forged_host_is_rejected_with_400(self) -> None:
        client = _client()
        resp = client.get("/health", headers={"host": "evil.example.org"})
        assert resp.status_code == 400


class TestTrustedHostsAllowlist:
    def test_development_defaults(self) -> None:
        settings = Settings(ENVIRONMENT="development")
        for host in ("localhost", "127.0.0.1", "testserver", "test"):
            assert host in settings.trusted_hosts

    def test_production_derives_railway_and_frontend_host(self) -> None:
        settings = Settings(
            ENVIRONMENT="production",
            RAILWAY_FRONTEND_URL="https://bayan-frontend-prod.up.railway.app",
        )
        hosts = settings.trusted_hosts
        assert "bayan-frontend-prod.up.railway.app" in hosts
        assert "*.railway.app" in hosts

    def test_production_non_railway_frontend_still_trusts_railway_api(self) -> None:
        # Regression: a Vercel (or custom-domain) frontend must not drop the
        # API's own *.railway.app host from the allowlist.  When it did,
        # TrustedHostMiddleware returned 400 for every request — including the
        # browser CORS preflight — and the login screen showed "No response
        # from server".
        settings = Settings(
            ENVIRONMENT="production",
            RAILWAY_FRONTEND_URL="https://bayan-frontend-two.vercel.app",
        )
        hosts = settings.trusted_hosts
        assert "bayan-frontend-two.vercel.app" in hosts
        assert "*.railway.app" in hosts

    def test_explicit_trusted_hosts_overrides_defaults(self) -> None:
        settings = Settings(
            ENVIRONMENT="production",
            TRUSTED_HOSTS=["api.bayan.example.com", "*.bayan.example.com"],
        )
        assert settings.trusted_hosts == [
            "api.bayan.example.com",
            "*.bayan.example.com",
        ]
