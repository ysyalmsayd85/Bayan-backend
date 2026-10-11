"""Tests for presentation/api/routers/authors_router.py (F3)."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.use_cases.authors.get_author_uc import (
    AuthorBookEntry,
    GetAuthorOutput,
)
from application.use_cases.authors.list_authors_uc import AuthorSummary, ListAuthorsOutput
from presentation.api.dependencies import get_get_author_uc, get_list_authors_uc
from presentation.api.routers.authors_router import router
from shared.errors import AppError
from shared.pagination import Page
from shared.result import Err, Ok

_TS = datetime(2024, 1, 1, tzinfo=UTC)


def _summary(aid: int, name: str, count: int, bio: str | None = None) -> AuthorSummary:
    return AuthorSummary(id=aid, name=name, book_count=count, bio=bio)


def _detail(aid: int, name: str, count: int = 1) -> GetAuthorOutput:
    return GetAuthorOutput(
        author_id=aid,
        name=name,
        bio="شاعر",
        book_count=count,
        books=[
            AuthorBookEntry(
                id=11,
                title="النبي",
                author=name,
                views=42,
            )
        ],
        total_books=1,
        page=Page.first(),
    )


@pytest.fixture
def app() -> FastAPI:
    return FastAPI()


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    app.include_router(router)
    return TestClient(app)


class TestListAuthors:
    def test_returns_authors_page(self, client: TestClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
        uc = AsyncMock(return_value=Ok(ListAuthorsOutput(items=[_summary(1, "باولو كويلو", 5)], total=1)))

        async def _override() -> AsyncMock:
            return uc

        app.dependency_overrides[get_list_authors_uc] = _override

        resp = client.get("/authors")
        assert resp.status_code == 200
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 1
        assert data["items"][0]["name"] == "باولو كويلو"
        assert data["items"][0]["book_count"] == 5
        assert data["page"] == 1

    def test_passes_search_and_pagination(
        self, client: TestClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        uc = AsyncMock(return_value=Ok(ListAuthorsOutput(items=[], total=0)))

        async def _override() -> AsyncMock:
            return uc

        app.dependency_overrides[get_list_authors_uc] = _override

        client.get("/authors?search=نجيب&limit=50&offset=25")
        assert uc.await_args is not None
        call = uc.await_args[0][0]
        assert call.search == "نجيب"
        assert call.page.limit == 50
        assert call.page.offset == 25

    def test_rejects_invalid_limit(self, client: TestClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
        uc = AsyncMock(return_value=Ok(ListAuthorsOutput(items=[], total=0)))

        async def _override() -> AsyncMock:
            return uc

        app.dependency_overrides[get_list_authors_uc] = _override

        resp = client.get("/authors?limit=0")
        assert resp.status_code == 422
        resp = client.get("/authors?limit=101")
        assert resp.status_code == 422

    def test_repo_error_maps_to_http_status(
        self, client: TestClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        uc = AsyncMock(return_value=Err(AppError.UNAVAILABLE))

        async def _override() -> AsyncMock:
            return uc

        app.dependency_overrides[get_list_authors_uc] = _override

        resp = client.get("/authors")
        assert resp.status_code == 503


class TestGetAuthor:
    def test_returns_author_with_books(self, client: TestClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
        uc = AsyncMock(return_value=Ok(_detail(7, "جبران خليل جبران")))

        async def _override() -> AsyncMock:
            return uc

        app.dependency_overrides[get_get_author_uc] = _override

        resp = client.get("/authors/7")
        assert resp.status_code == 200
        data = resp.json()
        assert data["id"] == 7
        assert data["name"] == "جبران خليل جبران"
        assert data["book_count"] == 1
        assert data["books"][0]["title"] == "النبي"
        assert data["books"][0]["views"] == 42

    def test_missing_author_is_404(self, client: TestClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
        uc = AsyncMock(return_value=Err(AppError.NOT_FOUND))

        async def _override() -> AsyncMock:
            return uc

        app.dependency_overrides[get_get_author_uc] = _override

        resp = client.get("/authors/999")
        assert resp.status_code == 404
