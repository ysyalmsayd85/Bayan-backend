"""Phase 1 tests — tenant-isolation enforcement (F1 / H-001 / 1.1, 1.2, 1.3).

Covers the resolver decision table for ``require_tenant_access`` /
``get_current_tenant``, the schema-follows-tenant invariant (F10), and the
middleware-ordering fix (Approach A) end-to-end through a mini ASGI app.
"""

from __future__ import annotations

import types
from typing import Any

import pytest
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from presentation.api import tenant_deps
from presentation.api.auth_deps import get_optional_user
from presentation.api.middleware.tenant_resolver import TenantResolverMiddleware
from presentation.api.tenant_deps import get_current_tenant, require_tenant_access
from shared.constants import DEFAULT_TENANT_ID
from shared.ids import TenantId, mk_tenant_id
from shared.tenant_context import TenantContext

TENANT_A = mk_tenant_id("00000000-0000-0000-0000-00000000000a")
TENANT_B = mk_tenant_id("00000000-0000-0000-0000-00000000000b")
USER_ID = "0000000000000000000000000000abcd"


def _reset() -> None:
    TenantContext.reset()


class _FakeRequest:
    """Minimal ``Request`` stand-in: headers + state + url."""

    def __init__(
        self,
        *,
        headers: dict[str, str] | None = None,
        tenant_id: TenantId | None = None,
        user_id: str | None = None,
    ) -> None:
        self.headers = headers or {}
        self.state = types.SimpleNamespace(tenant_id=tenant_id, user_id=user_id)
        self.method = "GET"
        self.url = types.SimpleNamespace(path="/test")

    @property
    def deps(self) -> Any:  # pragma: no cover — placeholder
        return None


async def _admin_true(_request: Request) -> bool:
    return True


async def _admin_false(_request: Request) -> bool:
    return False


async def _noop_audit(_request: Request, _jwt: TenantId, _target: TenantId) -> None:
    return None


# ─── 1.1 resolver decision table (unit) ───────────────────────────────────────


class TestResolverTable:
    """header / JWT / admin combinations for require_tenant_access."""

    @pytest.fixture(autouse=True)
    def _cleanup(self) -> None:
        _reset()
        yield
        _reset()

    async def test_header_only_opt_in(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """JWT-less public route opted-in: header tenant wins + scope activated."""
        monkeypatch.setattr(tenant_deps, "check_admin_any", _admin_false)
        dep = require_tenant_access(allow_anonymous_header=True)
        tenant = await dep(_FakeRequest(headers={"X-Tenant-ID": str(TENANT_A)}))
        assert tenant == TENANT_A
        assert TenantContext.get() == TENANT_A

    async def test_header_only_not_opt_in_defaults(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """JWT-less public route NOT opted-in falls back to the default tenant."""
        monkeypatch.setattr(tenant_deps, "check_admin_any", _admin_false)
        dep = require_tenant_access()
        tenant = await dep(_FakeRequest(headers={"X-Tenant-ID": str(TENANT_A)}))
        assert tenant == DEFAULT_TENANT_ID
        assert TenantContext.get() == DEFAULT_TENANT_ID

    async def test_no_header_jwt_only(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """JWT tenant used when no header is present."""
        monkeypatch.setattr(tenant_deps, "check_admin_any", _admin_false)
        dep = require_tenant_access()
        tenant = await dep(_FakeRequest(tenant_id=TENANT_B))
        assert tenant == TENANT_B

    async def test_no_header_no_jwt_default(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """No header + no JWT → default tenant."""
        monkeypatch.setattr(tenant_deps, "check_admin_any", _admin_false)
        dep = require_tenant_access()
        tenant = await dep(_FakeRequest())
        assert tenant == DEFAULT_TENANT_ID

    async def test_header_matches_jwt(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Matching header + JWT is unambiguous."""
        monkeypatch.setattr(tenant_deps, "check_admin_any", _admin_false)
        dep = require_tenant_access()
        tenant = await dep(_FakeRequest(headers={"X-Tenant-ID": str(TENANT_B)}, tenant_id=TENANT_B))
        assert tenant == TENANT_B

    async def test_header_mismatch_non_admin_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Mismatched header + non-admin → 403 (default-deny)."""
        monkeypatch.setattr(tenant_deps, "check_admin_any", _admin_false)
        dep = require_tenant_access()
        with pytest.raises(HTTPException) as exc:
            await dep(_FakeRequest(headers={"X-Tenant-ID": str(TENANT_A)}, tenant_id=TENANT_B))
        assert exc.value.status_code == 403
        assert exc.value.detail["code"] == "PERMISSION_DENIED"

    async def test_header_mismatch_admin_allowed_and_audited(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Mismatched header + admin → allowed and the override is audited."""
        audited: list[dict[str, Any]] = []
        monkeypatch.setattr(tenant_deps, "check_admin_any", _admin_true)

        async def _fake_audit(request: Request, jwt_tenant: TenantId, target: TenantId) -> None:
            audited.append({"jwt": jwt_tenant, "target": target})

        monkeypatch.setattr(tenant_deps, "_audit_tenant_override", _fake_audit)

        dep = require_tenant_access()
        tenant = await dep(_FakeRequest(headers={"X-Tenant-ID": str(TENANT_A)}, tenant_id=TENANT_B, user_id=USER_ID))
        assert tenant == TENANT_A
        assert TenantContext.get() == TENANT_A
        assert audited == [{"jwt": TENANT_B, "target": TENANT_A}]

    async def test_invalid_header_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A malformed X-Tenant-ID is default-denied with a 400."""
        monkeypatch.setattr(tenant_deps, "check_admin_any", _admin_false)
        dep = require_tenant_access()
        with pytest.raises(HTTPException) as exc:
            await dep(_FakeRequest(headers={"X-Tenant-ID": "not-a-uuid"}, tenant_id=TENANT_B))
        assert exc.value.status_code == 400
        assert exc.value.detail["code"] == "INVALID_INPUT"


# ─── 1.3 schema-follows-tenant (F10) ──────────────────────────────────────────


class TestTenantSchemaDivergence:
    """Setting the tenant resets the derived schema; it follows the tenant."""

    @pytest.fixture(autouse=True)
    def _cleanup(self) -> None:
        _reset()
        yield
        _reset()

    def test_set_resets_previous_schema(self) -> None:
        TenantContext.set_schema_name("tenant_acme")
        TenantContext.set(TENANT_B)
        assert TenantContext.get() == TENANT_B
        assert TenantContext.get_schema_name() is None

    def test_activate_default_tenant_sets_public_schema(self) -> None:
        tenant_deps._activate_tenant_scope(DEFAULT_TENANT_ID)
        assert TenantContext.get() == DEFAULT_TENANT_ID
        assert TenantContext.get_schema_name() == "public"

    def test_activate_nondefault_tenant_clears_explicit_schema(self) -> None:
        TenantContext.set_schema_name("tenant_stale")
        tenant_deps._activate_tenant_scope(TENANT_B)
        assert TenantContext.get() == TENANT_B
        assert TenantContext.get_schema_name() is None

    def test_auth_dep_re_resolves_schema(self) -> None:
        """get_optional_user's tenant propagation re-resolves the schema (F10)."""
        from presentation.api.auth_deps import _set_tenant_scope

        TenantContext.set_schema_name("tenant_stale")
        _set_tenant_scope(DEFAULT_TENANT_ID)
        assert TenantContext.get() == DEFAULT_TENANT_ID
        assert TenantContext.get_schema_name() == "public"


# ─── 1.2 middleware-ordering fix (API level) ──────────────────────────────────


async def _fake_optional_user(request: Request) -> str:
    """Simulate JWT verification: populate request.state from the token claims."""
    request.state.tenant_id = TENANT_B
    request.state.user_id = USER_ID
    return USER_ID


class TestMiddlewareOrdering:
    """The dependency re-activates the authoritative tenant inside call_next."""

    def _make_app(self) -> FastAPI:
        app = FastAPI()
        app.add_middleware(TenantResolverMiddleware)
        app.dependency_overrides[get_optional_user] = _fake_optional_user

        @app.get("/whoami")
        async def whoami(tenant: TenantId = Depends(get_current_tenant)) -> dict[str, str]:
            return {"tenant": str(tenant), "ctx": str(TenantContext.get() or "")}

        return app

    def test_jwt_tenant_wins_over_provisional_default(self) -> None:
        """No header: the JWT tenant replaces the middleware's default scope."""
        app = self._make_app()
        resp = TestClient(app, raise_server_exceptions=False).get("/whoami")
        assert resp.status_code == 200
        body = resp.json()
        assert body["tenant"] == str(TENANT_B)
        assert body["ctx"] == str(TENANT_B)

    def test_mismatched_header_without_admin_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(tenant_deps, "check_admin_any", _admin_false)
        resp = TestClient(self._make_app(), raise_server_exceptions=False).get(
            "/whoami", headers={"X-Tenant-ID": str(TENANT_A)}
        )
        assert resp.status_code == 403
        assert resp.json()["detail"]["code"] == "PERMISSION_DENIED"

    def test_mismatched_header_admin_override_allowed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(tenant_deps, "check_admin_any", _admin_true)
        monkeypatch.setattr(tenant_deps, "_audit_tenant_override", _noop_audit)
        resp = TestClient(self._make_app(), raise_server_exceptions=False).get(
            "/whoami", headers={"X-Tenant-ID": str(TENANT_A)}
        )
        assert resp.status_code == 200
        assert resp.json()["tenant"] == str(TENANT_A)
        assert resp.json()["ctx"] == str(TENANT_A)

    def test_public_route_opt_in_honours_header(self) -> None:
        app = FastAPI()

        @app.get("/catalog")
        async def catalog(tenant: TenantId = Depends(require_tenant_access(allow_anonymous_header=True))):
            return {"tenant": str(tenant)}

        resp = TestClient(app).get("/catalog", headers={"X-Tenant-ID": str(TENANT_A)})
        assert resp.status_code == 200
        assert resp.json()["tenant"] == str(TENANT_A)

    def test_public_route_not_opt_in_uses_default_tenant(self) -> None:
        app = FastAPI()

        @app.get("/catalog")
        async def catalog(tenant: TenantId = Depends(require_tenant_access())):
            return {"tenant": str(tenant)}

        resp = TestClient(app).get("/catalog", headers={"X-Tenant-ID": str(TENANT_A)})
        assert resp.status_code == 200
        assert resp.json()["tenant"] == str(DEFAULT_TENANT_ID)
