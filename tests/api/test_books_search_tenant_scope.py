"""Regression tests for ``GET /books/search`` tenant scoping (F-1 / F-P1-02).

Two defects compounded to make a SQL-visible seeded book return ``total: 0``:

1. ``books_router.search_books`` declared no auth dependency, so nothing ever
   populated ``request.state.tenant_id``.  ``_enforce_tenant_access`` therefore
   fell through to the all-zeros DEFAULT tenant for *authenticated* callers, and
   since the frontend never sends ``X-Tenant-ID``, a tenant's own books were
   invisible.
2. ``SqlalchemyBookRepo.search`` scoped the raw SQL with a strict
   ``books.tenant_id = :tenant_id`` comparison while ``get_by_id`` used
   ``_resolve_book_tenant_ids`` with an ``IN`` clause.  Per that helper's own
   docstring a caller must see its own tenant *and* the shared DEFAULT catalog,
   so the two read paths disagreed.

These tests pin both behaviours, plus the anonymous and cross-tenant cases that
must not change.
"""

from __future__ import annotations

import inspect
import time
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.dto.search_dto import SearchQueryDTO
from application.ports.external.cache_port import CachePort
from application.ports.external.jwt_port import JwtClaims
from application.ports.repositories.book_repo import BookRepo
from domain.entities.book import Book
from infrastructure.adapters.sqlalchemy_book_repo import _book_tenant_filter
from presentation.api import tenant_deps
from presentation.api.dependencies import get_book_repo, get_cache_port, get_jwt_port
from presentation.api.routers.books_router import router, search_books
from shared.errors import TokenInvalidError
from shared.ids import BookId
from shared.pagination import Page, Paginated
from shared.result import Ok
from shared.tenant_context import TenantContext
from tests.conftest import DEFAULT_TEST_TENANT

# The shared public catalog tenant (all zeros) — see _resolve_book_tenant_ids.
DEFAULT_CATALOG_TENANT = "00000000000000000000000000000000"
# A different, non-default tenant used to prove the caller's own books win.
OTHER_TENANT = "00000000-0000-0000-8000-0000000000ff"


def _book(book_id: int = 1, title: str = "كتاب") -> Book:
    return Book(
        tenant_id=DEFAULT_TEST_TENANT,
        id=BookId(book_id),
        title=title,
        author="مؤلف",
        description="وصف",
        tags="اختبار",
        file_url="https://example.com/book.pdf",
    )


def _fake_jwt(tenant_id: str | None) -> AsyncMock:
    """A JwtPort whose verify_access_token yields claims for *tenant_id*."""
    port = AsyncMock()

    async def _verify(token: str) -> JwtClaims:
        if token != "valid-token":
            raise TokenInvalidError("bad token")
        return JwtClaims(
            sub="00000000-0000-4000-8000-000000000001",
            exp=int(time.time()) + 3600,
            iat=int(time.time()),
            session_id="sess-1",
            tenant_id=tenant_id,
        )

    port.verify_access_token = AsyncMock(side_effect=_verify)
    return port


@pytest.fixture
def mock_book_repo() -> AsyncMock:
    repo = AsyncMock(spec=BookRepo)
    repo.search = AsyncMock(return_value=Ok(Paginated(items=[], total=0, page=Page(limit=20, offset=0))))
    return repo


@pytest.fixture
def app(mock_book_repo: AsyncMock) -> FastAPI:
    application = FastAPI()
    application.include_router(router)
    application.dependency_overrides[get_book_repo] = lambda: mock_book_repo
    cache = AsyncMock(spec=CachePort)
    cache.get = AsyncMock(return_value=None)
    cache.set = AsyncMock()
    application.dependency_overrides[get_cache_port] = lambda: cache
    return application


def _client(app: FastAPI, jwt_tenant: str | None) -> TestClient:
    app.dependency_overrides[get_jwt_port] = lambda: _fake_jwt(jwt_tenant)
    return TestClient(app)


class TestSearchTenantResolution:
    def test_authenticated_caller_searches_its_own_tenant(self, app: FastAPI, mock_book_repo: AsyncMock) -> None:
        """Defect 1: the JWT tenant must reach the repo's tenant scope.

        Previously nothing set request.state.tenant_id, so the request was
        scoped to the all-zeros DEFAULT catalog and the caller's own books were
        invisible regardless of what raw SQL could see.
        """
        seen: list[str | None] = []
        original = mock_book_repo.search

        async def _capture(dto: SearchQueryDTO):  # type: ignore[no-untyped-def]
            seen.append(TenantContext.get())
            return await original(dto)

        mock_book_repo.search = AsyncMock(side_effect=_capture)
        client = _client(app, str(DEFAULT_TEST_TENANT))

        resp = client.get("/books/search", params={"q": "كتاب"}, headers={"Authorization": "Bearer valid-token"})

        assert resp.status_code == 200, resp.text
        assert seen == [str(DEFAULT_TEST_TENANT)], (
            "the JWT's tenant must be the active scope; DEFAULT would hide the caller's own catalog"
        )

    def test_anonymous_caller_still_resolves_to_the_default_catalog(
        self, app: FastAPI, mock_book_repo: AsyncMock
    ) -> None:
        """No token → the shared DEFAULT catalog, exactly as before the fix."""
        seen: list[str | None] = []
        original = mock_book_repo.search

        async def _capture(dto: SearchQueryDTO):  # type: ignore[no-untyped-def]
            seen.append(TenantContext.get())
            return await original(dto)

        mock_book_repo.search = AsyncMock(side_effect=_capture)
        client = _client(app, None)

        resp = client.get("/books/search", params={"q": "كتاب"})

        assert resp.status_code == 200, resp.text
        assert seen == [DEFAULT_CATALOG_TENANT]

    def test_invalid_token_is_ignored_and_falls_back_to_default(self, app: FastAPI, mock_book_repo: AsyncMock) -> None:
        """get_optional_user never raises, so a bad token must not 500/401."""
        client = _client(app, None)
        resp = client.get("/books/search", params={"q": "كتاب"}, headers={"Authorization": "Bearer garbage"})

        assert resp.status_code == 200, resp.text

    def test_matching_tenant_header_is_honoured(self, app: FastAPI, mock_book_repo: AsyncMock) -> None:
        client = _client(app, str(DEFAULT_TEST_TENANT))
        resp = client.get(
            "/books/search",
            params={"q": "كتاب"},
            headers={"Authorization": "Bearer valid-token", "X-Tenant-ID": str(DEFAULT_TEST_TENANT)},
        )

        assert resp.status_code == 200, resp.text

    def test_cross_tenant_header_is_denied(self, app: FastAPI, mock_book_repo: AsyncMock, monkeypatch) -> None:
        """Header that disagrees with the JWT tenant must stay 403 (no leak)."""
        # _enforce_tenant_access consults check_admin_any on a mismatch, which
        # resolves the admin key through the DI container. Pin it to non-admin so
        # the denial path is exercised deterministically.
        monkeypatch.setattr(tenant_deps, "check_admin_any", AsyncMock(return_value=False))
        client = _client(app, str(DEFAULT_TEST_TENANT))
        resp = client.get(
            "/books/search",
            params={"q": "كتاب"},
            headers={"Authorization": "Bearer valid-token", "X-Tenant-ID": OTHER_TENANT},
        )

        assert resp.status_code == 403, resp.text

    def test_admin_override_is_still_permitted(self, app: FastAPI, mock_book_repo: AsyncMock, monkeypatch) -> None:
        """An admin may still widen the scope via X-Tenant-ID (unchanged)."""
        monkeypatch.setattr(tenant_deps, "check_admin_any", AsyncMock(return_value=True))
        client = _client(app, str(DEFAULT_TEST_TENANT))
        resp = client.get(
            "/books/search",
            params={"q": "كتاب"},
            headers={"Authorization": "Bearer valid-token", "X-Tenant-ID": OTHER_TENANT},
        )

        assert resp.status_code == 200, resp.text


class TestBookTenantFilter:
    def test_own_tenant_plus_shared_catalog(self) -> None:
        """Defect 2: the raw SQL must use the IN-list, not strict equality."""
        TenantContext.set(DEFAULT_TEST_TENANT)
        try:
            fragment, params = _book_tenant_filter()
        finally:
            TenantContext.reset()

        assert "books.tenant_id IN (" in fragment
        assert "books.tenant_id =" not in fragment
        assert set(params.values()) == {str(DEFAULT_TEST_TENANT), DEFAULT_CATALOG_TENANT}

    def test_default_tenant_sees_only_the_shared_catalog(self) -> None:
        TenantContext.set(DEFAULT_CATALOG_TENANT)
        try:
            fragment, params = _book_tenant_filter()
        finally:
            TenantContext.reset()

        assert "books.tenant_id IN (" in fragment
        assert list(params.values()) == [DEFAULT_CATALOG_TENANT]

    def test_no_tenant_scope_stays_unscoped(self) -> None:
        TenantContext.reset()
        fragment, params = _book_tenant_filter()

        assert fragment == ""
        assert params == {}


def test_get_optional_user_is_declared_before_the_tenant_dependency() -> None:
    """Dependency order matters: the JWT claim must land before the tenant merge.

    FastAPI resolves parameters in declaration order, so if require_tenant_access
    were declared first it would read request.state.tenant_id before
    get_optional_user had a chance to write it — reinstating defect 1 in a form
    no behavioural test above would catch.
    """
    params = list(inspect.signature(search_books).parameters)
    assert params.index("_user") < params.index("_tenant")
