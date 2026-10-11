"""Tests for presentation/api/routers/billing_router.py — Billing endpoints.

Also covers the A1 tenant-hopping / IDOR security fix (``require_billing_tenant``).
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from application.use_cases.billing.get_current_plan_uc import GetCurrentPlanUseCase
from application.use_cases.billing.list_available_tiers_uc import ListAvailableTiersUseCase
from application.use_cases.billing.select_tier_uc import SelectTierUseCase
from presentation.api.auth_deps import get_current_user
from presentation.api.dependencies import (
    get_current_plan_uc,
    get_list_tiers_uc,
    get_select_tier_uc,
)
from presentation.api.routers.billing_router import require_billing_tenant, router
from shared.errors import AppError
from shared.ids import TenantId
from shared.result import Err, Ok

TEST_TENANT = TenantId("test-tenant")
MOCK_TENANT = TenantId("00000000000000000000000000000000")


class _FakeTier:
    tier = "FREE"
    max_books = 100
    max_users = 5
    api_rate_per_minute = 30
    harvester_priority = 1


class _FakePlan:
    tenant_id = TEST_TENANT
    tier = "FREE"
    limits = _FakeTier()


@pytest.fixture
def mock_list_tiers_uc() -> AsyncMock:
    return AsyncMock(spec=ListAvailableTiersUseCase)


@pytest.fixture
def mock_select_tier_uc() -> AsyncMock:
    return AsyncMock(spec=SelectTierUseCase)


@pytest.fixture
def mock_current_plan_uc() -> AsyncMock:
    return AsyncMock(spec=GetCurrentPlanUseCase)


@pytest.fixture
def app(
    mock_list_tiers_uc: AsyncMock,
    mock_select_tier_uc: AsyncMock,
    mock_current_plan_uc: AsyncMock,
) -> FastAPI:
    app = FastAPI()
    app.include_router(router)

    app.dependency_overrides[get_list_tiers_uc] = lambda: mock_list_tiers_uc
    app.dependency_overrides[get_select_tier_uc] = lambda: mock_select_tier_uc
    app.dependency_overrides[get_current_plan_uc] = lambda: mock_current_plan_uc
    # A1: the endpoints now require authentication-bound tenant ownership.
    app.dependency_overrides[require_billing_tenant] = lambda: TEST_TENANT
    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


class TestListTiers:
    def test_list_tiers_ok(self, client: TestClient, mock_list_tiers_uc: AsyncMock) -> None:
        mock_list_tiers_uc.return_value = Ok([_FakeTier()])

        resp = client.get("/billing/tiers")

        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["tier"] == "FREE"
        assert data[0]["max_books"] == 100

    def test_list_tiers_empty(self, client: TestClient, mock_list_tiers_uc: AsyncMock) -> None:
        mock_list_tiers_uc.return_value = Ok([])

        resp = client.get("/billing/tiers")

        assert resp.status_code == 200
        assert resp.json() == []

    def test_list_tiers_error(self, client: TestClient, mock_list_tiers_uc: AsyncMock) -> None:
        mock_list_tiers_uc.return_value = Err(AppError.INTERNAL)

        resp = client.get("/billing/tiers")
        assert resp.status_code in (400, 500, 503)


class TestSelectTier:
    def test_select_tier_ok(self, client: TestClient, mock_select_tier_uc: AsyncMock) -> None:
        mock_select_tier_uc.return_value = Ok("PRO")

        resp = client.post("/billing/select", json={"tier": "PRO"})

        assert resp.status_code == 200
        data = resp.json()
        assert data["tier"] == "PRO"

    def test_select_tier_error(self, client: TestClient, mock_select_tier_uc: AsyncMock) -> None:
        mock_select_tier_uc.return_value = Err(AppError.INVALID_INPUT)

        resp = client.post("/billing/select", json={"tier": "FREE"})
        assert resp.status_code in (400, 500)


class TestCurrentPlan:
    def test_current_plan_ok(self, client: TestClient, mock_current_plan_uc: AsyncMock) -> None:
        mock_current_plan_uc.return_value = Ok(_FakePlan())

        resp = client.get("/billing/current")

        assert resp.status_code == 200
        data = resp.json()
        assert data["tier"] == "FREE"
        assert data["limits"]["max_books"] == 100

    def test_current_plan_not_found(self, client: TestClient, mock_current_plan_uc: AsyncMock) -> None:
        mock_current_plan_uc.return_value = Err(AppError.NOT_FOUND)

        resp = client.get("/billing/current")
        assert resp.status_code in (400, 404, 500)


# ── A1 Security: tenant-hopping / IDOR ─────────────────────────────────────────


def _make_auth_app(jwt_tenant: str) -> FastAPI:
    """Build an app that exercises real ``require_billing_tenant``.

    ``get_current_user`` is stubbed to (a) reject missing/invalid Bearer tokens
    and (b) propagate a chosen JWT tenant to ``request.state.tenant_id`` —
    mirroring the real auth_deps behaviour for a valid token.  The plan use
    case is stubbed so the endpoint resolves after a successful tenant check.
    """
    app = FastAPI()
    app.include_router(router)

    from fastapi import Header, HTTPException

    async def _auth(request: Request, authorization: str | None = Header(default=None, alias="Authorization")) -> None:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="unauthenticated")
        request.state.tenant_id = TenantId(jwt_tenant)

    mock_plan = AsyncMock()
    mock_plan.return_value = Ok(_FakePlan())

    app.dependency_overrides[get_current_user] = _auth
    app.dependency_overrides[get_current_plan_uc] = lambda: mock_plan
    return app


class TestRequireBillingTenant:
    """Security regression: billing mutating routes must be authenticated and
    must refuse to operate on a tenant other than the JWT-issued tenant."""

    @pytest.fixture
    def auth_app(self) -> FastAPI:
        return _make_auth_app(MOCK_TENANT)

    @pytest.fixture
    def auth_client(self, auth_app: FastAPI) -> TestClient:
        return TestClient(auth_app)

    def test_unauthenticated_is_rejected(self, auth_client: TestClient) -> None:
        resp = auth_client.get("/billing/current")
        assert resp.status_code == 401

    def test_matching_tenant_header_is_allowed(self, auth_client: TestClient) -> None:
        resp = auth_client.get(
            "/billing/current",
            headers={"Authorization": "Bearer token", "X-Tenant-ID": MOCK_TENANT},
        )
        assert resp.status_code == 200  # tenant matches JWT -> no 403

    def test_foreign_tenant_header_is_forbidden(self, auth_client: TestClient) -> None:
        resp = auth_client.get(
            "/billing/current",
            headers={"Authorization": "Bearer token", "X-Tenant-ID": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"},
        )
        assert resp.status_code == 403
