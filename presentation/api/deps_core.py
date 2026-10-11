"""presentation/api/deps_core.py.

Core dependency providers: container access, error mapping, and fundamental
repositories/ports used across all routers.

Extracted from dependencies.py (944-line god object) in Stage 2.3.
"""

from __future__ import annotations

from typing import TypeVar

from fastapi import Depends, HTTPException, Request

from application.ports.external.cache_port import CachePort
from application.ports.external.file_storage_port import FileStoragePort
from application.ports.repositories.author_repo import AuthorRepo
from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.category_repo import CategoryRepo
from application.use_cases.authors.get_author_uc import GetAuthorUseCase
from application.use_cases.authors.list_authors_uc import ListAuthorsUseCase
from application.use_cases.categories.list_categories_uc import ListCategoriesUseCase
from application.use_cases.recommendations.recommend_books_uc import RecommendBooksUseCase
from application.use_cases.request_book_use_case import RequestBookUseCase
from application.use_cases.search_books_use_case import SearchBooksUseCase
from application.use_cases.translation.translate_text_uc import TranslateTextUseCase
from shared.errors import AppError
from shared.ids import TenantId
from shared.tenant_context import TenantContext

_Key = TypeVar("_Key")


# ── Container access ──────────────────────────────────────────────────────────


def get_container(request: Request) -> object:
    """Return the shared DI container stored on app.state by the lifespan."""
    deps = getattr(request.app.state, "deps", None)
    if deps is None:
        raise HTTPException(
            status_code=503,
            detail={"detail": "Service dependencies are not initialised.", "code": "SERVICE_UNAVAILABLE"},
        )
    return deps


def resolve_dep(container: object, key: type[_Key], label: str) -> _Key:
    """Resolve *key* from the container via its ``resolve()`` method or 503."""
    resolver = getattr(container, "resolve", None)
    if resolver is None:
        raise HTTPException(
            status_code=503, detail={"detail": "Container has no resolve() method.", "code": "SERVICE_UNAVAILABLE"}
        )
    try:
        return resolver(key)
    except KeyError:
        raise HTTPException(
            status_code=503,
            detail={
                "detail": f"Dependency '{label}' is not wired in the composition root.",
                "code": "SERVICE_UNAVAILABLE",
            },
        ) from None


# ── Typed providers (use cases) ───────────────────────────────────────────────


def get_search_use_case(container: object = Depends(get_container)) -> SearchBooksUseCase:
    """Resolve the SearchBooksUseCase from the DI container."""
    return resolve_dep(container, SearchBooksUseCase, "SearchBooksUseCase")


def get_request_use_case(container: object = Depends(get_container)) -> RequestBookUseCase:
    """Resolve the RequestBookUseCase from the DI container."""
    return resolve_dep(container, RequestBookUseCase, "RequestBookUseCase")


def get_translate_text_uc(container: object = Depends(get_container)) -> TranslateTextUseCase:
    """Resolve the TranslateTextUseCase from the DI container."""
    return resolve_dep(container, TranslateTextUseCase, "TranslateTextUseCase")


# ── Typed providers (repositories / ports) ────────────────────────────────────


def get_book_repo(container: object = Depends(get_container)) -> BookRepo:
    """Resolve the BookRepo from the DI container."""
    return resolve_dep(container, BookRepo, "BookRepo")  # type: ignore[type-abstract]


def get_author_repo(container: object = Depends(get_container)) -> AuthorRepo:
    """Resolve the AuthorRepo from the DI container."""
    return resolve_dep(container, AuthorRepo, "AuthorRepo")  # type: ignore[type-abstract]


def get_get_author_uc(container: object = Depends(get_container)) -> GetAuthorUseCase:
    """Resolve the GetAuthorUseCase from the DI container."""
    return resolve_dep(container, GetAuthorUseCase, "GetAuthorUseCase")


def get_list_authors_uc(container: object = Depends(get_container)) -> ListAuthorsUseCase:
    """Resolve the ListAuthorsUseCase from the DI container."""
    return resolve_dep(container, ListAuthorsUseCase, "ListAuthorsUseCase")


def get_category_repo(container: object = Depends(get_container)) -> CategoryRepo:
    """Resolve the CategoryRepo from the DI container."""
    return resolve_dep(container, CategoryRepo, "CategoryRepo")  # type: ignore[type-abstract]


def get_list_categories_uc(container: object = Depends(get_container)) -> ListCategoriesUseCase:
    """Resolve the ListCategoriesUseCase from the DI container."""
    return resolve_dep(container, ListCategoriesUseCase, "ListCategoriesUseCase")


def get_recommend_books_uc(container: object = Depends(get_container)) -> RecommendBooksUseCase:
    """Resolve the RecommendBooksUseCase from the DI container."""
    return resolve_dep(container, RecommendBooksUseCase, "RecommendBooksUseCase")


def get_file_storage(container: object = Depends(get_container)) -> FileStoragePort:
    """Resolve the FileStoragePort from the DI container."""
    return resolve_dep(container, FileStoragePort, "FileStoragePort")  # type: ignore[type-abstract]


def get_cache_port(container: object = Depends(get_container)) -> CachePort:
    """Resolve the CachePort from the DI container."""
    return resolve_dep(container, CachePort, "CachePort")  # type: ignore[type-abstract]


def _require_tenant_container(container: object = Depends(get_container)) -> TenantId:
    """Extract the current tenant ID from the task-local context, or raise 400."""
    tenant_id = TenantContext.get()
    if tenant_id is None:
        raise HTTPException(status_code=400, detail={"detail": "Tenant context is required", "code": "BAD_REQUEST"})
    return tenant_id


# ── D10 Unified error codes ────────────────────────────────────────────────

_APP_ERROR_TO_CODE: dict[AppError, str] = {
    AppError.NOT_FOUND: "NOT_FOUND",
    AppError.CONFLICT: "CONFLICT",
    AppError.INVALID_INPUT: "INVALID_INPUT",
    AppError.FORBIDDEN: "PERMISSION_DENIED",
    AppError.UNAVAILABLE: "UNAVAILABLE",
    AppError.INTERNAL: "INTERNAL",
    AppError.STORAGE_UNAVAILABLE: "UNAVAILABLE",
    AppError.STORAGE_ERROR: "INTERNAL",
    AppError.UNAUTHENTICATED: "UNAUTHENTICATED",
    AppError.TOKEN_EXPIRED: "TOKEN_EXPIRED",
    AppError.TOKEN_INVALID: "TOKEN_INVALID",
    AppError.IDENTITY_CONFLICT: "CONFLICT",
    AppError.VERIFICATION_REQUIRED: "VERIFICATION_REQUIRED",
    AppError.ACCOUNT_PENDING_DELETION: "PERMISSION_DENIED",
    AppError.RATE_LIMITED: "RATE_LIMITED",
    AppError.INVALID_ARGUMENT: "INVALID_INPUT",
    AppError.PARSE_ERROR: "INTERNAL",
    AppError.EXTERNAL_ERROR: "UNAVAILABLE",
    AppError.FILE_TOO_LARGE: "INVALID_INPUT",
    AppError.QUOTA_EXCEEDED: "QUOTA_EXCEEDED",
    AppError.EMAIL_ALREADY_EXISTS: "CONFLICT",
    AppError.EMAIL_ALREADY_VERIFIED: "CONFLICT",
    AppError.VERIFICATION_CODE_INVALID: "INVALID_INPUT",
    AppError.UNSUPPORTED_ARCHIVE: "INVALID_INPUT",
}

_STATUS_BY_NAME: dict[str, int] = {
    "NOT_FOUND": 404,
    "CONFLICT": 409,
    "INVALID_INPUT": 400,
    "FORBIDDEN": 403,
    "UNAVAILABLE": 503,
    "INTERNAL": 500,
    "STORAGE_UNAVAILABLE": 503,
    "STORAGE_ERROR": 500,
    "UNAUTHENTICATED": 401,
    "TOKEN_EXPIRED": 401,
    "TOKEN_INVALID": 401,
    "IDENTITY_CONFLICT": 409,
    "VERIFICATION_REQUIRED": 422,
    "ACCOUNT_PENDING_DELETION": 403,
    "RATE_LIMITED": 429,
    "INVALID_ARGUMENT": 400,
    "PARSE_ERROR": 500,
    "EXTERNAL_ERROR": 502,
    "FILE_TOO_LARGE": 400,
    "QUOTA_EXCEEDED": 429,
    "EMAIL_ALREADY_EXISTS": 409,
    "EMAIL_ALREADY_VERIFIED": 409,
    "VERIFICATION_CODE_INVALID": 400,
    "UNSUPPORTED_ARCHIVE": 400,
}


def app_error_to_status(err: AppError) -> int:
    """Translate an ``AppError`` to an HTTP status code (defaults to 500)."""
    name = getattr(err, "name", str(err))
    return _STATUS_BY_NAME.get(name, 500)


def app_error_to_code(err: AppError) -> str:
    """Translate an ``AppError`` to a D10 error code (defaults to ``INTERNAL``)."""
    return _APP_ERROR_TO_CODE.get(err, "INTERNAL")


def http_error(err: AppError, *, detail: str | None = None) -> HTTPException:
    """Build an ``HTTPException`` from an ``AppError`` (D10 unified error body)."""
    status = app_error_to_status(err)
    code = app_error_to_code(err)
    return HTTPException(
        status_code=status,
        detail={
            "detail": detail or getattr(err, "name", str(err)),
            "code": code,
        },
    )
