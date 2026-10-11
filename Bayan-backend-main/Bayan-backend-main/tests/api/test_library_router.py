"""Tests for presentation/api/routers/library_router.py — Library endpoints."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.ports.repositories.library_repo import LibraryRepo
from application.use_cases.library.add_book_to_collection_use_case import AddBookToCollectionUseCase
from application.use_cases.library.create_collection_use_case import CreateCollectionUseCase
from application.use_cases.library.delete_collection_use_case import DeleteCollectionUseCase
from application.use_cases.library.get_recently_viewed_use_case import GetRecentlyViewedUseCase
from application.use_cases.library.get_saved_books_use_case import GetSavedBooksUseCase
from application.use_cases.library.list_collections_use_case import ListCollectionsUseCase
from application.use_cases.library.record_recently_viewed_use_case import RecordRecentlyViewedUseCase
from application.use_cases.library.remove_book_from_collection_use_case import (
    RemoveBookFromCollectionUseCase,
)
from application.use_cases.library.save_book_use_case import SaveBookUseCase
from application.use_cases.library.unsave_book_use_case import UnsaveBookUseCase
from application.use_cases.library.update_collection_use_case import UpdateCollectionUseCase
from presentation.api.auth_deps import get_current_user
from presentation.api.dependencies import (
    get_add_book_to_collection_uc,
    get_container,
    get_create_collection_uc,
    get_delete_collection_uc,
    get_get_recently_viewed_uc,
    get_get_saved_books_uc,
    get_list_collections_uc,
    get_record_recently_viewed_uc,
    get_remove_book_from_collection_uc,
    get_save_book_uc,
    get_unsave_book_uc,
    get_update_collection_uc,
)
from presentation.api.routers.library_router import router
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok

TEST_USER_ID = UserId("test-user-id")


class _FakeSavedBook:
    book_id = "book-1"
    title = "كتاب اختبار"
    author = "مؤلف"
    category_id = 1
    category_name = "أدب"
    views = 10
    downloads = 5
    has_file = True
    saved_at = "2025-01-01T00:00:00Z"
    added_at = "2025-01-01T00:00:00Z"
    viewed_at = "2025-01-01T00:00:00Z"
    cover_url = None
    progress = None
    downloaded = False
    file_size_mb = None
    content_format = None


class _FakeSavedBooksOutput:
    def __init__(self):
        self.books = [_FakeSavedBook()]
        self.total = 1


class _FakeCollection:
    id = "col-1"
    name = "مفضلاتي"
    description = "مجموعة المفضلات"
    book_count = 3
    created_at = "2025-01-01T00:00:00Z"


class _FakeCollectionsOutput:
    def __init__(self):
        self.collections = [_FakeCollection()]
        self.total = 1


class _FakeRecentlyViewedOutput:
    def __init__(self):
        self.books = [_FakeSavedBook()]
        self.total = 1


@pytest.fixture
def mock_get_saved_books_uc() -> AsyncMock:
    return AsyncMock(spec=GetSavedBooksUseCase)


@pytest.fixture
def mock_save_book_uc() -> AsyncMock:
    return AsyncMock(spec=SaveBookUseCase)


@pytest.fixture
def mock_unsave_book_uc() -> AsyncMock:
    return AsyncMock(spec=UnsaveBookUseCase)


@pytest.fixture
def mock_list_collections_uc() -> AsyncMock:
    return AsyncMock(spec=ListCollectionsUseCase)


@pytest.fixture
def mock_create_collection_uc() -> AsyncMock:
    return AsyncMock(spec=CreateCollectionUseCase)


@pytest.fixture
def mock_update_collection_uc() -> AsyncMock:
    return AsyncMock(spec=UpdateCollectionUseCase)


@pytest.fixture
def mock_delete_collection_uc() -> AsyncMock:
    return AsyncMock(spec=DeleteCollectionUseCase)


@pytest.fixture
def mock_add_book_to_collection_uc() -> AsyncMock:
    return AsyncMock(spec=AddBookToCollectionUseCase)


@pytest.fixture
def mock_remove_book_from_collection_uc() -> AsyncMock:
    return AsyncMock(spec=RemoveBookFromCollectionUseCase)


@pytest.fixture
def mock_get_recently_viewed_uc() -> AsyncMock:
    return AsyncMock(spec=GetRecentlyViewedUseCase)


@pytest.fixture
def mock_record_recently_viewed_uc() -> AsyncMock:
    return AsyncMock(spec=RecordRecentlyViewedUseCase)


@pytest.fixture
def mock_library_repo() -> AsyncMock:
    return AsyncMock(spec=LibraryRepo)


@pytest.fixture
def app(
    mock_get_saved_books_uc: AsyncMock,
    mock_save_book_uc: AsyncMock,
    mock_unsave_book_uc: AsyncMock,
    mock_list_collections_uc: AsyncMock,
    mock_create_collection_uc: AsyncMock,
    mock_update_collection_uc: AsyncMock,
    mock_delete_collection_uc: AsyncMock,
    mock_add_book_to_collection_uc: AsyncMock,
    mock_remove_book_from_collection_uc: AsyncMock,
    mock_get_recently_viewed_uc: AsyncMock,
    mock_record_recently_viewed_uc: AsyncMock,
    mock_library_repo: AsyncMock,
) -> FastAPI:
    app = FastAPI()
    app.include_router(router)

    async def _get_user() -> UserId:
        return TEST_USER_ID

    app.dependency_overrides[get_current_user] = _get_user
    app.dependency_overrides[get_get_saved_books_uc] = lambda: mock_get_saved_books_uc
    app.dependency_overrides[get_save_book_uc] = lambda: mock_save_book_uc
    app.dependency_overrides[get_unsave_book_uc] = lambda: mock_unsave_book_uc
    app.dependency_overrides[get_list_collections_uc] = lambda: mock_list_collections_uc
    app.dependency_overrides[get_create_collection_uc] = lambda: mock_create_collection_uc
    app.dependency_overrides[get_update_collection_uc] = lambda: mock_update_collection_uc
    app.dependency_overrides[get_delete_collection_uc] = lambda: mock_delete_collection_uc
    app.dependency_overrides[get_add_book_to_collection_uc] = lambda: mock_add_book_to_collection_uc
    app.dependency_overrides[get_remove_book_from_collection_uc] = lambda: mock_remove_book_from_collection_uc
    app.dependency_overrides[get_get_recently_viewed_uc] = lambda: mock_get_recently_viewed_uc
    app.dependency_overrides[get_record_recently_viewed_uc] = lambda: mock_record_recently_viewed_uc

    class _FakeContainer:
        def resolve(self, cls: type) -> object:
            if cls is LibraryRepo:
                return mock_library_repo
            raise ValueError(f"Unexpected dependency: {cls}")

    app.dependency_overrides[get_container] = lambda: _FakeContainer()
    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


class TestSavedBooks:
    def test_get_saved_books_empty(self, client: TestClient, mock_get_saved_books_uc: AsyncMock) -> None:
        output = _FakeSavedBooksOutput()
        output.books = []
        output.total = 0
        mock_get_saved_books_uc.return_value = Ok(output)

        resp = client.get("/users/me/saved-books")

        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 0
        assert data["books"] == []

    def test_get_saved_books_with_data(self, client: TestClient, mock_get_saved_books_uc: AsyncMock) -> None:
        mock_get_saved_books_uc.return_value = Ok(_FakeSavedBooksOutput())

        resp = client.get("/users/me/saved-books")

        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 1
        assert data["books"][0]["title"] == "كتاب اختبار"

    def test_save_book_ok(self, client: TestClient, mock_save_book_uc: AsyncMock) -> None:
        mock_save_book_uc.return_value = Ok(True)

        resp = client.post("/users/me/saved-books/1")

        assert resp.status_code == 201
        assert resp.json()["saved"] is True

    def test_save_book_error(self, client: TestClient, mock_save_book_uc: AsyncMock) -> None:
        mock_save_book_uc.return_value = Err(AppError.NOT_FOUND)

        resp = client.post("/users/me/saved-books/999")
        assert resp.status_code in (400, 404)

    def test_unsave_book_ok(self, client: TestClient, mock_unsave_book_uc: AsyncMock) -> None:
        mock_unsave_book_uc.return_value = Ok(True)

        resp = client.delete("/users/me/saved-books/1")

        assert resp.status_code == 200
        assert resp.json()["saved"] is False


class TestCollections:
    def test_list_collections_empty(self, client: TestClient, mock_list_collections_uc: AsyncMock) -> None:
        output = _FakeCollectionsOutput()
        output.collections = []
        output.total = 0
        mock_list_collections_uc.return_value = Ok(output)

        resp = client.get("/users/me/collections")

        assert resp.status_code == 200
        assert resp.json()["total"] == 0

    def test_list_collections_with_data(self, client: TestClient, mock_list_collections_uc: AsyncMock) -> None:
        mock_list_collections_uc.return_value = Ok(_FakeCollectionsOutput())

        resp = client.get("/users/me/collections")

        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 1
        assert data["collections"][0]["name"] == "مفضلاتي"

    def test_create_collection_ok(self, client: TestClient, mock_create_collection_uc: AsyncMock) -> None:
        mock_create_collection_uc.return_value = Ok(_FakeCollection())

        resp = client.post("/users/me/collections", json={"name": "مفضلاتي"})

        assert resp.status_code == 201
        assert resp.json()["name"] == "مفضلاتي"

    def test_create_collection_error(self, client: TestClient, mock_create_collection_uc: AsyncMock) -> None:
        mock_create_collection_uc.return_value = Err(AppError.INTERNAL)

        resp = client.post("/users/me/collections", json={"name": "مفضلاتي"})
        assert resp.status_code in (400, 500, 503)

    def test_update_collection_ok(self, client: TestClient, mock_update_collection_uc: AsyncMock) -> None:
        mock_update_collection_uc.return_value = Ok(True)

        resp = client.put("/users/me/collections/col-1", json={"name": "جديد"})

        assert resp.status_code == 200
        assert resp.json()["updated"] is True

    def test_delete_collection_ok(self, client: TestClient, mock_delete_collection_uc: AsyncMock) -> None:
        mock_delete_collection_uc.return_value = Ok(True)

        resp = client.delete("/users/me/collections/col-1")

        assert resp.status_code == 204

    def test_add_book_to_collection_ok(self, client: TestClient, mock_add_book_to_collection_uc: AsyncMock) -> None:
        mock_add_book_to_collection_uc.return_value = Ok(True)

        resp = client.post("/users/me/collections/col-1/books", json={"book_id": 1})

        assert resp.status_code == 201
        assert resp.json()["added"] is True

    def test_remove_book_from_collection_ok(
        self, client: TestClient, mock_remove_book_from_collection_uc: AsyncMock
    ) -> None:
        mock_remove_book_from_collection_uc.return_value = Ok(True)

        resp = client.delete("/users/me/collections/col-1/books/1")

        assert resp.status_code == 204


class TestRecentlyViewed:
    def test_get_recently_viewed_empty(self, client: TestClient, mock_get_recently_viewed_uc: AsyncMock) -> None:
        output = _FakeRecentlyViewedOutput()
        output.books = []
        mock_get_recently_viewed_uc.return_value = Ok(output)

        resp = client.get("/users/me/recently-viewed")

        assert resp.status_code == 200
        assert resp.json()["books"] == []

    def test_get_recently_viewed_with_data(self, client: TestClient, mock_get_recently_viewed_uc: AsyncMock) -> None:
        mock_get_recently_viewed_uc.return_value = Ok(_FakeRecentlyViewedOutput())

        resp = client.get("/users/me/recently-viewed")

        assert resp.status_code == 200
        assert len(resp.json()["books"]) == 1

    def test_record_recently_viewed_ok(self, client: TestClient, mock_record_recently_viewed_uc: AsyncMock) -> None:
        mock_record_recently_viewed_uc.return_value = Ok(True)

        resp = client.post("/users/me/recently-viewed", json={"book_id": 1})

        assert resp.status_code == 201
        assert resp.json()["recorded"] is True
