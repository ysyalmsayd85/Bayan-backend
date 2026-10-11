from __future__ import annotations

import logging

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from application.use_cases.library.add_book_to_collection_use_case import (
    AddBookToCollectionInput,
    AddBookToCollectionUseCase,
)
from application.use_cases.library.create_collection_use_case import (
    CreateCollectionInput,
    CreateCollectionUseCase,
)
from application.use_cases.library.delete_collection_use_case import (
    DeleteCollectionInput,
    DeleteCollectionUseCase,
)
from application.use_cases.library.get_recently_viewed_use_case import (
    GetRecentlyViewedInput,
    GetRecentlyViewedUseCase,
)
from application.use_cases.library.get_saved_books_use_case import (
    GetSavedBooksInput,
    GetSavedBooksUseCase,
)
from application.use_cases.library.list_collections_use_case import (
    ListCollectionsInput,
    ListCollectionsUseCase,
)
from application.use_cases.library.record_recently_viewed_use_case import (
    RecordRecentlyViewedInput,
    RecordRecentlyViewedUseCase,
)
from application.use_cases.library.remove_book_from_collection_use_case import (
    RemoveBookFromCollectionInput,
    RemoveBookFromCollectionUseCase,
)
from application.use_cases.library.save_book_use_case import (
    SaveBookInput,
    SaveBookUseCase,
)
from application.use_cases.library.unsave_book_use_case import (
    UnsaveBookInput,
    UnsaveBookUseCase,
)
from application.use_cases.library.update_collection_use_case import (
    UpdateCollectionInput,
    UpdateCollectionUseCase,
)
from presentation.api.auth_deps import get_current_user
from presentation.api.dependencies import (
    get_add_book_to_collection_uc,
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
    http_error,
)
from shared.errors import AppError
from shared.ids import UserId

logger = logging.getLogger("bayan.api.library")

router = APIRouter(prefix="/users/me", tags=["library"])


# ── Schemas ──────────────────────────────────────────────────────────────


class BookBriefOut(BaseModel):
    id: str
    title: str = ""
    author: str = ""
    category_id: int | None = None
    category_name: str = ""
    views: int = 0
    downloads: int = 0
    has_file: bool = False
    added_at: str = ""


class SavedBookOut(BookBriefOut):
    saved_at: str = ""
    cover_url: str | None = None
    progress: float | None = None
    downloaded: bool = False
    file_size_mb: float | None = None
    content_format: str | None = None


class SavedBooksOut(BaseModel):
    books: list[SavedBookOut] = Field(default_factory=list)
    total: int = 0


class SaveBookResult(BaseModel):
    saved: bool = True


class CollectionOut(BaseModel):
    id: str
    name: str
    description: str = ""
    book_count: int = 0
    created_at: str = ""


class CollectionsOut(BaseModel):
    collections: list[CollectionOut] = Field(default_factory=list)
    total: int = 0


class CreateCollectionIn(BaseModel):
    name: str
    description: str = ""


class UpdateCollectionIn(BaseModel):
    name: str | None = None
    description: str | None = None


class AddBookToCollectionIn(BaseModel):
    book_id: int


class RecentlyViewedOut(BaseModel):
    books: list[SavedBookOut] = Field(default_factory=list)


class RecordRecentlyViewedIn(BaseModel):
    book_id: int


# ── Endpoints ────────────────────────────────────────────────────────────

# Saved books


@router.get("/saved-books", response_model=SavedBooksOut)
async def get_saved_books(
    current_user: UserId = Depends(get_current_user),
    uc: GetSavedBooksUseCase = Depends(get_get_saved_books_uc),
) -> SavedBooksOut:
    result = await uc(GetSavedBooksInput(user_id=current_user))
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return SavedBooksOut(
        books=[
            SavedBookOut(
                id=str(b.book_id),
                saved_at=b.saved_at,
                title=b.title,
                author=b.author,
                category_id=b.category_id,
                category_name=b.category_name,
                views=b.views,
                downloads=b.downloads,
                has_file=b.has_file,
                added_at=b.added_at,
                cover_url=b.cover_url,
                progress=b.progress,
                downloaded=b.downloaded,
                file_size_mb=b.file_size_mb,
                content_format=b.content_format,
            )
            for b in output.books
        ],
        total=output.total,
    )


@router.post("/saved-books/{book_id}", response_model=SaveBookResult, status_code=201)
async def save_book(
    book_id: int,
    current_user: UserId = Depends(get_current_user),
    uc: SaveBookUseCase = Depends(get_save_book_uc),
) -> SaveBookResult:
    result = await uc(SaveBookInput(user_id=current_user, book_id=book_id))
    if result.is_err():
        raise http_error(result.unwrap_err())
    return SaveBookResult(saved=True)


@router.delete("/saved-books/{book_id}", response_model=SaveBookResult)
async def unsave_book(
    book_id: int,
    current_user: UserId = Depends(get_current_user),
    uc: UnsaveBookUseCase = Depends(get_unsave_book_uc),
) -> SaveBookResult:
    result = await uc(UnsaveBookInput(user_id=current_user, book_id=book_id))
    if result.is_err():
        raise http_error(result.unwrap_err())
    return SaveBookResult(saved=False)


# Collections


@router.get("/collections", response_model=CollectionsOut)
async def list_collections(
    current_user: UserId = Depends(get_current_user),
    uc: ListCollectionsUseCase = Depends(get_list_collections_uc),
) -> CollectionsOut:
    try:
        result = await uc(ListCollectionsInput(user_id=current_user))
    except Exception as exc:
        logger.warning("list_collections failed: %s", exc, exc_info=True)
        raise http_error(AppError.INTERNAL)
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return CollectionsOut(
        collections=[
            CollectionOut(
                id=c.id,
                name=c.name,
                description=c.description,
                book_count=c.book_count,
                created_at=c.created_at,
            )
            for c in output.collections
        ],
        total=output.total,
    )


@router.post("/collections", response_model=CollectionOut, status_code=201)
async def create_collection(
    body: CreateCollectionIn,
    current_user: UserId = Depends(get_current_user),
    uc: CreateCollectionUseCase = Depends(get_create_collection_uc),
) -> CollectionOut:
    try:
        result = await uc(
            CreateCollectionInput(
                user_id=current_user,
                name=body.name,
                description=body.description,
            )
        )
    except Exception as exc:
        logger.warning("create_collection failed: %s", exc, exc_info=True)
        raise http_error(AppError.INTERNAL)
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return CollectionOut(
        id=output.id,
        name=output.name,
        description=output.description,
        created_at=output.created_at,
    )


@router.put("/collections/{collection_id}")
async def update_collection(
    collection_id: str,
    body: UpdateCollectionIn,
    current_user: UserId = Depends(get_current_user),
    uc: UpdateCollectionUseCase = Depends(get_update_collection_uc),
) -> dict:
    result = await uc(
        UpdateCollectionInput(
            user_id=current_user,
            collection_id=collection_id,
            name=body.name,
            description=body.description,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    return {"updated": True}


@router.delete("/collections/{collection_id}", status_code=204)
async def delete_collection(
    collection_id: str,
    current_user: UserId = Depends(get_current_user),
    uc: DeleteCollectionUseCase = Depends(get_delete_collection_uc),
) -> None:
    result = await uc(DeleteCollectionInput(user_id=current_user, collection_id=collection_id))
    if result.is_err():
        raise http_error(result.unwrap_err())


@router.post("/collections/{collection_id}/books", status_code=201)
async def add_book_to_collection(
    collection_id: str,
    body: AddBookToCollectionIn,
    current_user: UserId = Depends(get_current_user),
    uc: AddBookToCollectionUseCase = Depends(get_add_book_to_collection_uc),
) -> dict:
    result = await uc(AddBookToCollectionInput(user_id=current_user, collection_id=collection_id, book_id=body.book_id))
    if result.is_err():
        raise http_error(result.unwrap_err())
    return {"added": True}


@router.delete("/collections/{collection_id}/books/{book_id}", status_code=204)
async def remove_book_from_collection(
    collection_id: str,
    book_id: int,
    current_user: UserId = Depends(get_current_user),
    uc: RemoveBookFromCollectionUseCase = Depends(get_remove_book_from_collection_uc),
) -> None:
    result = await uc(RemoveBookFromCollectionInput(user_id=current_user, collection_id=collection_id, book_id=book_id))
    if result.is_err():
        raise http_error(result.unwrap_err())


# Recently viewed


@router.get("/recently-viewed", response_model=RecentlyViewedOut)
async def get_recently_viewed(
    current_user: UserId = Depends(get_current_user),
    uc: GetRecentlyViewedUseCase = Depends(get_get_recently_viewed_uc),
) -> RecentlyViewedOut:
    result = await uc(GetRecentlyViewedInput(user_id=current_user))
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return RecentlyViewedOut(
        books=[
            SavedBookOut(
                id=str(b.book_id),
                viewed_at=b.viewed_at,
                title=b.title,
                author=b.author,
                category_id=b.category_id,
                category_name=b.category_name,
                views=b.views,
                downloads=b.downloads,
                has_file=b.has_file,
                added_at=b.added_at,
            )
            for b in output.books
        ],
    )


@router.post("/recently-viewed", status_code=201)
async def record_recently_viewed(
    body: RecordRecentlyViewedIn,
    current_user: UserId = Depends(get_current_user),
    uc: RecordRecentlyViewedUseCase = Depends(get_record_recently_viewed_uc),
) -> dict:
    try:
        result = await uc(RecordRecentlyViewedInput(user_id=current_user, book_id=body.book_id))
    except Exception as exc:
        logger.warning("record_recently_viewed failed: %s", exc, exc_info=True)
        raise http_error(AppError.INTERNAL)
    if result.is_err():
        raise http_error(result.unwrap_err())
    return {"recorded": True}
