"""Tests for presentation/api/routers/categories_router.py (C3)."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.use_cases.categories.list_categories_uc import (
    CategoryNode,
    ListCategoriesOutput,
    ListCategoriesUseCase,
)
from presentation.api.deps_core import get_list_categories_uc
from presentation.api.routers.categories_router import router
from shared.errors import AppError
from shared.result import Err, Ok


@pytest.fixture
def mock_uc() -> AsyncMock:
    return AsyncMock(spec=ListCategoriesUseCase)


@pytest.fixture
def app(mock_uc: AsyncMock) -> FastAPI:
    app = FastAPI()
    app.include_router(router)

    async def _override() -> AsyncMock:
        return mock_uc

    app.dependency_overrides[get_list_categories_uc] = _override
    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


def _node(cat_id: int, name: str, parent_id: int | None = None, **kw) -> CategoryNode:
    return CategoryNode(id=cat_id, name=name, parent_id=parent_id, **kw)


class TestListCategories:
    def test_empty_list(self, client: TestClient, mock_uc: AsyncMock) -> None:
        mock_uc.return_value = Ok(ListCategoriesOutput(categories=[]))

        resp = client.get("/categories")

        assert resp.status_code == 200
        assert resp.json() == []

    def test_returns_flat_categories_with_count_and_children(self, client: TestClient, mock_uc: AsyncMock) -> None:
        adab = _node(1, "أدب", None, book_count=7, children=[_node(2, "روايات", 1, book_count=3)])
        oloom = _node(3, "علوم", None, book_count=4)
        mock_uc.return_value = Ok(ListCategoriesOutput(categories=[adab, oloom]))

        resp = client.get("/categories")

        assert resp.status_code == 200
        data = resp.json()
        # Backward-compatible flat shape: repo order, parent_id preserved.
        assert len(data) == 2
        assert data[0]["name"] == "أدب"
        assert data[0]["parent_id"] is None
        assert data[0]["book_count"] == 7
        # New nested children field.
        children = data[0]["children"]
        assert children == [{"id": 2, "name": "روايات", "parent_id": 1, "book_count": 3, "children": []}]
        assert data[1]["name"] == "علوم"
        assert data[1]["children"] == []
        assert data[1]["book_count"] == 4

    def test_orphan_child_is_kept_flat(self, client: TestClient, mock_uc: AsyncMock) -> None:
        riwayat = _node(2, "روايات", 999, book_count=3)
        mock_uc.return_value = Ok(ListCategoriesOutput(categories=[riwayat]))

        resp = client.get("/categories")

        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["id"] == 2
        assert data[0]["parent_id"] == 999

    def test_uc_error_returns_error(self, client: TestClient, mock_uc: AsyncMock) -> None:
        mock_uc.return_value = Err(AppError.INTERNAL)

        resp = client.get("/categories")

        assert resp.status_code == 500
