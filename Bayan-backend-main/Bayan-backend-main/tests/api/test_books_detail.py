"""Tests for books_router.py — /{book_id}, /{book_id}/license, /{book_id}/download."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request as StarletteRequest

from application.ports.external.cache_port import CachePort
from application.ports.external.file_storage_port import FileStoragePort
from application.ports.repositories.book_repo import BookRepo
from application.services.download_limit_enforcer import DownloadLimitEnforcer
from application.services.download_token_service import DownloadTokenService
from application.use_cases.download.issue_download_token_use_case import IssueDownloadTokenUseCase
from domain.entities.book import Book
from presentation.api.auth_deps import get_current_user
from presentation.api.dependencies import get_book_repo, get_cache_port, get_file_storage
from presentation.api.deps_auth import get_jwt_port
from presentation.api.routers.books_router import (
    get_download_limit_enforcer,
    get_download_token_service,
    get_issue_download_token_uc,
    router,
)
from shared.errors import AppError, TokenInvalidError
from shared.ids import BookId, TenantId, mk_user_id
from shared.result import Err, Ok
from shared.tenant_context import TenantContext

TEST_TENANT = TenantId("test-tenant")
TEST_USER = mk_user_id()


def _anonymous_jwt_port() -> AsyncMock:
    """A JwtPort that never resolves a user, standing in for a headerless call."""
    port = AsyncMock()
    port.verify_access_token = AsyncMock(side_effect=TokenInvalidError("no token"))
    return port


def _make_book(
    book_id: int,
    title: str = "كتاب",
    file_url: str | None = "https://example.com/book.pdf",
    license_type: str | None = "CC-BY",
    license_url: str | None = "https://creativecommons.org/licenses/by/4.0/",
    **kwargs,
) -> Book:
    return Book(
        tenant_id=TEST_TENANT,
        id=BookId(book_id),
        title=title,
        author="مؤلف",
        description="وصف",
        category_id=1,
        tags="اختبار",
        added_at=datetime.now(UTC),
        views=10,
        downloads=5,
        file_url=file_url,
        file_size_mb=1.5,
        license_type=license_type,
        license_url=license_url,
        **kwargs,
    )


@pytest.fixture
def mock_book_repo() -> AsyncMock:
    return AsyncMock(spec=BookRepo)


@pytest.fixture
def mock_cache() -> AsyncMock:
    return AsyncMock(spec=CachePort)


@pytest.fixture
def mock_file_storage() -> AsyncMock:
    return AsyncMock(spec=FileStoragePort)


@pytest.fixture
def token_service() -> DownloadTokenService:
    return DownloadTokenService("x" * 32, ttl_seconds=300)


@pytest.fixture
def limit_enforcer() -> DownloadLimitEnforcer:
    return DownloadLimitEnforcer(max_downloads=2, window_seconds=60)


@pytest.fixture
def issue_uc(
    mock_book_repo: AsyncMock,
    token_service: DownloadTokenService,
) -> IssueDownloadTokenUseCase:
    return IssueDownloadTokenUseCase(
        book_repo=mock_book_repo,
        token_service=token_service,
    )


@pytest.fixture
def app(
    mock_book_repo: AsyncMock,
    mock_cache: AsyncMock,
    mock_file_storage: AsyncMock,
    token_service: DownloadTokenService,
    limit_enforcer: DownloadLimitEnforcer,
    issue_uc: IssueDownloadTokenUseCase,
) -> FastAPI:
    app = FastAPI()
    app.include_router(router)

    # Mirror the production TenantResolverMiddleware so the L-4 download-proxy
    # tenant checks are exercised with X-Tenant-ID.  Existing tests send no
    # header, so TenantContext stays None and their behaviour is unchanged.
    class _TenantForHeader(BaseHTTPMiddleware):
        async def dispatch(
            self,
            request: StarletteRequest,
            call_next,  # type: ignore[no-untyped-def]
        ):
            header = request.headers.get("X-Tenant-ID")
            if header:
                TenantContext.set(TenantId(header))
            try:
                return await call_next(request)
            finally:
                TenantContext.reset()

    app.add_middleware(_TenantForHeader)

    app.dependency_overrides[get_book_repo] = lambda: mock_book_repo
    app.dependency_overrides[get_cache_port] = lambda: mock_cache
    app.dependency_overrides[get_file_storage] = lambda: mock_file_storage
    app.dependency_overrides[get_download_token_service] = lambda: token_service
    app.dependency_overrides[get_download_limit_enforcer] = lambda: limit_enforcer
    app.dependency_overrides[get_issue_download_token_uc] = lambda: issue_uc
    app.dependency_overrides[get_current_user] = lambda: TEST_USER

    # /{book_id} and /{book_id}/license resolve get_optional_user so an
    # authenticated caller's JWT tenant reaches require_tenant_access (F-1).
    # get_optional_user depends on the container-resolved get_jwt_port, and this
    # bare test app has no app.state.deps, so without this override every
    # request dies in get_container with 503. These tests send no Authorization
    # header, so the real port would never be consulted; the stub mirrors that
    # anonymous outcome.
    app.dependency_overrides[get_jwt_port] = _anonymous_jwt_port
    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


class TestGetBook:
    def test_get_book_ok(self, client: TestClient, mock_book_repo: AsyncMock) -> None:
        book = _make_book(1)
        mock_book_repo.get_by_id = AsyncMock(return_value=Ok(book))

        resp = client.get("/books/1")

        assert resp.status_code == 200
        data = resp.json()
        assert data["id"] == 1
        assert data["title"] == "كتاب"
        assert data["author"] == "مؤلف"

    def test_get_book_not_found(self, client: TestClient, mock_book_repo: AsyncMock) -> None:
        mock_book_repo.get_by_id = AsyncMock(return_value=Err(AppError.NOT_FOUND))

        resp = client.get("/books/999")

        assert resp.status_code == 404


class TestGetBookLicense:
    def test_get_license_ok(self, client: TestClient, mock_book_repo: AsyncMock) -> None:
        book = _make_book(1, license_type="CC-BY", license_url="https://creativecommons.org/licenses/by/4.0/")
        mock_book_repo.get_by_id = AsyncMock(return_value=Ok(book))

        resp = client.get("/books/1/license")

        assert resp.status_code == 200
        data = resp.json()
        assert data["book_id"] == 1
        assert data["license_type"] == "CC-BY"
        assert "creativecommons.org" in data["license_url"]

    def test_get_license_no_license(self, client: TestClient, mock_book_repo: AsyncMock) -> None:
        book = _make_book(1, license_type=None, license_url=None)
        mock_book_repo.get_by_id = AsyncMock(return_value=Ok(book))

        resp = client.get("/books/1/license")

        assert resp.status_code == 404

    def test_get_license_book_not_found(self, client: TestClient, mock_book_repo: AsyncMock) -> None:
        mock_book_repo.get_by_id = AsyncMock(return_value=Err(AppError.NOT_FOUND))

        resp = client.get("/books/999/license")

        assert resp.status_code == 404


class TestGetDownloadUrl:
    def test_download_requires_auth(self, client: TestClient, app: FastAPI) -> None:
        from fastapi import HTTPException

        def _deny() -> None:
            raise HTTPException(status_code=401, detail="unauthenticated")

        app.dependency_overrides[get_current_user] = _deny

        resp = client.get("/books/1/download")

        assert resp.status_code == 401

    def test_download_ok(self, client: TestClient, mock_book_repo: AsyncMock) -> None:
        book = _make_book(1, file_url="https://r2.example.com/books/1.pdf")
        mock_book_repo.get_by_id = AsyncMock(return_value=Ok(book))

        resp = client.get("/books/1/download")

        assert resp.status_code == 200
        data = resp.json()
        assert data["book_id"] == 1
        assert data["title"] == "كتاب"
        assert data["token"]
        # L-3: the signed token is issued as a separate field and is NOT embedded
        # in the download URL — it must never leak through access logs/proxies.
        assert data["download_url"] == "http://testserver/books/1/download-file"
        assert "token" not in data["download_url"]
        assert data["expires_in"] == 300
        assert data["file_size_mb"] == 1.5
        # Band-2 (F3/F11): no raw public URL — the legacy field is gone entirely.
        assert "legacy_download_url" not in data

    def test_download_no_file_url(self, client: TestClient, mock_book_repo: AsyncMock) -> None:
        book = _make_book(1, file_url=None)
        mock_book_repo.get_by_id = AsyncMock(return_value=Ok(book))

        resp = client.get("/books/1/download")

        assert resp.status_code == 404

    def test_download_book_not_found(self, client: TestClient, mock_book_repo: AsyncMock) -> None:
        mock_book_repo.get_by_id = AsyncMock(return_value=Err(AppError.NOT_FOUND))

        resp = client.get("/books/999/download")

        assert resp.status_code == 404


class TestDownloadFileProxy:
    def _issue(
        self,
        client: TestClient,
        mock_book_repo: AsyncMock,
    ) -> str:
        book = _make_book(1, file_url="https://r2.example.com/books/1.pdf")
        mock_book_repo.get_by_id = AsyncMock(return_value=Ok(book))
        resp = client.get("/books/1/download")
        assert resp.status_code == 200
        return resp.json()["token"]

    def test_download_file_ok(
        self,
        client: TestClient,
        mock_book_repo: AsyncMock,
        mock_file_storage: AsyncMock,
    ) -> None:
        token = self._issue(client, mock_book_repo)
        mock_file_storage.fetch_file = AsyncMock(return_value=Ok(b"%PDF-1.7 fake book bytes"))

        resp = client.get("/books/1/download-file", headers={"X-Download-Token": token})

        assert resp.status_code == 200
        assert resp.content == b"%PDF-1.7 fake book bytes"
        assert resp.headers["content-type"].startswith("application/pdf")
        assert "attachment" in resp.headers["content-disposition"]

    def test_download_file_header_token(
        self,
        client: TestClient,
        mock_book_repo: AsyncMock,
        mock_file_storage: AsyncMock,
    ) -> None:
        # L-3: the signed token is carried in the X-Download-Token header so it
        # never appears in the URL query string / access logs.
        token = self._issue(client, mock_book_repo)
        mock_file_storage.fetch_file = AsyncMock(return_value=Ok(b"%PDF-1.7 fake book bytes"))

        resp = client.get("/books/1/download-file", headers={"X-Download-Token": token})

        assert resp.status_code == 200
        assert resp.content == b"%PDF-1.7 fake book bytes"

    def test_download_file_missing_token(
        self,
        client: TestClient,
        mock_book_repo: AsyncMock,
        mock_file_storage: AsyncMock,
    ) -> None:
        token = self._issue(client, mock_book_repo)
        mock_file_storage.fetch_file = AsyncMock(return_value=Ok(b"%PDF-1.7 fake book bytes"))

        resp = client.get("/books/1/download-file")

        assert resp.status_code == 401
        assert resp.json()["detail"]["code"] == "TOKEN_INVALID"

    def test_download_file_query_token_ignored(
        self,
        client: TestClient,
        mock_book_repo: AsyncMock,
        mock_file_storage: AsyncMock,
    ) -> None:
        # R12: the ?token= query form is dead — a valid token smuggled through
        # the URL must NOT be honored, so it can never (usefully) leak via
        # proxy/access-log URL capture.  Only the header form authenticates.
        token = self._issue(client, mock_book_repo)
        mock_file_storage.fetch_file = AsyncMock(return_value=Ok(b"%PDF-1.7 fake book bytes"))

        resp = client.get("/books/1/download-file", params={"token": token})

        assert resp.status_code == 401
        assert resp.json()["detail"]["code"] == "TOKEN_INVALID"
        mock_file_storage.fetch_file.assert_not_called()

    def test_download_file_tenant_header_mismatch(
        self,
        client: TestClient,
        mock_book_repo: AsyncMock,
        mock_file_storage: AsyncMock,
        token_service: DownloadTokenService,
    ) -> None:
        # L-4: a token issued for this book but served while acting as another
        # tenant must be rejected.  The book belongs to TEST_TENANT.
        book = _make_book(1, file_url="https://r2.example.com/books/1.pdf")
        mock_book_repo.get_by_id = AsyncMock(return_value=Ok(book))
        mock_file_storage.fetch_file = AsyncMock(return_value=Ok(b"%PDF-1.7 fake book bytes"))

        token = self._issue(client, mock_book_repo)

        resp = client.get(
            "/books/1/download-file",
            headers={"X-Download-Token": token, "X-Tenant-ID": "another-tenant"},
        )

        assert resp.status_code == 403
        assert resp.json()["detail"]["code"] == "PERMISSION_DENIED"

    def test_download_file_token_tenant_mismatch(
        self,
        client: TestClient,
        mock_book_repo: AsyncMock,
        mock_file_storage: AsyncMock,
        token_service: DownloadTokenService,
    ) -> None:
        # L-4: a token explicitly bound to a different tenant than the book's
        # own tenant must be rejected even before the header/context check.
        book = _make_book(1, file_url="https://r2.example.com/books/1.pdf")
        mock_book_repo.get_by_id = AsyncMock(return_value=Ok(book))
        mock_file_storage.fetch_file = AsyncMock(return_value=Ok(b"%PDF-1.7 fake book bytes"))

        foreign_token, _, _ = token_service.issue(
            user_id=TEST_USER,
            book_id=BookId(1),
            file_uri="https://r2.example.com/books/1.pdf",
            tenant_id=TenantId("tenant-a"),
        )

        resp = client.get(
            "/books/1/download-file",
            headers={"X-Download-Token": foreign_token},
        )

        assert resp.status_code == 403
        assert resp.json()["detail"]["code"] == "PERMISSION_DENIED"

    def test_download_file_streams_chunks(
        self,
        client: TestClient,
        mock_book_repo: AsyncMock,
        mock_file_storage: AsyncMock,
    ) -> None:
        # Band-1 (F4): the proxy streams the object chunk-by-chunk instead of
        # materialising it with iter([bytes]); content is byte-for-byte identical.
        async def _chunks() -> Any:
            for part in (b"%PDF-", b"1.7 ", b"streamed ", b"book", b" bytes"):
                yield part

        token = self._issue(client, mock_book_repo)
        mock_file_storage.fetch_file = AsyncMock(return_value=Ok(_chunks()))

        resp = client.get("/books/1/download-file", headers={"X-Download-Token": token})

        assert resp.status_code == 200
        assert resp.content == b"%PDF-1.7 streamed book bytes"

    def test_download_file_missing_book_no_quota(
        self,
        client: TestClient,
        mock_book_repo: AsyncMock,
        mock_file_storage: AsyncMock,
        token_service: DownloadTokenService,
        limit_enforcer: DownloadLimitEnforcer,
    ) -> None:
        # Band-1 (F7): a nonexistent book must not consume quota.
        t, _, _ = token_service.issue(
            user_id=TEST_USER, book_id=BookId(999), file_uri="https://r2.example.com/books/999.pdf"
        )
        mock_book_repo.get_by_id = AsyncMock(return_value=Err(AppError.NOT_FOUND))
        mock_file_storage.fetch_file = AsyncMock(return_value=Ok(b"%PDF-1.7"))

        resp = client.get("/books/999/download-file", headers={"X-Download-Token": t})

        assert resp.status_code == 404
        assert asyncio.run(limit_enforcer.usage(TEST_USER)) == 0
        mock_file_storage.fetch_file.assert_not_called()

    def test_download_file_missing_file_no_quota(
        self,
        client: TestClient,
        mock_book_repo: AsyncMock,
        mock_file_storage: AsyncMock,
        token_service: DownloadTokenService,
        limit_enforcer: DownloadLimitEnforcer,
    ) -> None:
        # Band-1 (F7): a book whose object is missing must not consume quota.
        t, _, _ = token_service.issue(
            user_id=TEST_USER, book_id=BookId(1), file_uri="https://r2.example.com/books/1.pdf"
        )
        mock_book_repo.get_by_id = AsyncMock(return_value=Ok(_make_book(1)))
        mock_file_storage.fetch_file = AsyncMock(return_value=Err(AppError.NOT_FOUND))

        resp = client.get("/books/1/download-file", headers={"X-Download-Token": t})

        assert resp.status_code == 404
        assert asyncio.run(limit_enforcer.usage(TEST_USER)) == 0

    def test_download_file_success_consumes_quota_once(
        self,
        client: TestClient,
        mock_book_repo: AsyncMock,
        mock_file_storage: AsyncMock,
        limit_enforcer: DownloadLimitEnforcer,
    ) -> None:
        token = self._issue(client, mock_book_repo)
        mock_file_storage.fetch_file = AsyncMock(return_value=Ok(b"%PDF-1.7"))

        resp = client.get("/books/1/download-file", headers={"X-Download-Token": token})

        assert resp.status_code == 200
        assert asyncio.run(limit_enforcer.usage(TEST_USER)) == 1

    def test_download_file_invalid_token(self, client: TestClient) -> None:
        resp = client.get("/books/1/download-file", headers={"X-Download-Token": "not-a-real-token"})

        assert resp.status_code == 401

    def test_download_file_expired_token(self, client: TestClient) -> None:
        import time

        import jwt as pyjwt

        payload = {
            "sub": str(TEST_USER),
            "book": 1,
            "ath": "https://r2.example.com/books/1.pdf",
            "tenant": None,
            "jti": "expired-jti",
            "iat": int(time.time()) - 1000,
            "exp": int(time.time()) - 500,
            "iss": "bayan-download",
            "aud": "bayan-download",
        }
        expired = pyjwt.encode(payload, "x" * 32, algorithm="HS256")

        resp = client.get("/books/1/download-file", headers={"X-Download-Token": expired})

        assert resp.status_code == 401

    def test_download_file_wrong_book(self, client: TestClient, token_service: DownloadTokenService) -> None:
        t, _, _ = token_service.issue(
            user_id=TEST_USER, book_id=BookId(1), file_uri="https://r2.example.com/books/1.pdf"
        )

        resp = client.get("/books/2/download-file", headers={"X-Download-Token": t})

        assert resp.status_code == 403

    def test_download_file_over_limit(
        self,
        client: TestClient,
        mock_book_repo: AsyncMock,
        mock_file_storage: AsyncMock,
    ) -> None:
        mock_file_storage.fetch_file = AsyncMock(return_value=Ok(b"%PDF-1.7"))
        resp = None
        for _ in range(3):
            token = self._issue(client, mock_book_repo)
            resp = client.get("/books/1/download-file", headers={"X-Download-Token": token})

        # limit_enforcer allows 2 per window → third call rejected
        assert resp is not None
        assert resp.status_code == 429

    async def test_download_file_revoked(
        self,
        client: TestClient,
        mock_book_repo: AsyncMock,
        mock_file_storage: AsyncMock,
        token_service: DownloadTokenService,
    ) -> None:
        token = self._issue(client, mock_book_repo)
        jti = (await token_service.verify(token)).token.jti
        await token_service.revoke(jti)

        resp = client.get("/books/1/download-file", headers={"X-Download-Token": token})

        assert resp.status_code == 401


class TestLegacyDownloadRemoved:
    # Band-1 (F3): the unauthenticated raw-URL redirect is gone.  The only path
    # to object bytes is the token-gated storage proxy.
    def test_legacy_path_gone(self, client: TestClient) -> None:
        resp = client.get("/books/1/download/legacy", follow_redirects=False)

        assert resp.status_code == 404  # route removed — no 302 to a raw URL

    def test_no_raw_url_without_valid_token(self, client: TestClient, mock_file_storage: AsyncMock) -> None:
        resp = client.get("/books/1/download-file", headers={"X-Download-Token": "garbage"})

        assert resp.status_code == 401
        mock_file_storage.get_public_url.assert_not_called()
        mock_file_storage.fetch_file.assert_not_called()
