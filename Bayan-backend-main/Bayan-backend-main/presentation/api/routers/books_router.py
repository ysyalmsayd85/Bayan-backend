"""presentation/api/routers/books_router.py.

──────────────────────────────────────────────────────────────────────────────
HTTP router for book resources.

Endpoints
─────────
GET  /books/search              — full-text search (BookRepo.search)
GET  /books/{book_id}           — fetch one book (BookRepo.get_by_id)
GET  /books/{book_id}/download  — resolve the entitled, expiring download URL (R2)
GET  /books/{book_id}/download-file  — token-gated storage proxy (F3/F4/F7)

Note: Book request endpoint lives in ``requests_router.py`` (POST /requests).
"""

from __future__ import annotations

import hashlib
import logging
import time
from collections.abc import AsyncIterator, Iterable

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from application.dto.search_dto import SearchIntent, SearchQueryDTO
from application.ports.external.cache_port import CachePort
from application.ports.external.file_storage_port import FileStoragePort
from application.ports.repositories.book_repo import BookRepo
from application.services.download_limit_enforcer import DownloadLimitEnforcer
from application.services.download_token_service import (
    DownloadTokenService,
    DownloadTokenStatus,
)
from application.use_cases.download.issue_download_token_use_case import (
    IssueDownloadTokenInput,
    IssueDownloadTokenUseCase,
)
from presentation.api.auth_deps import get_current_user, get_optional_user
from presentation.api.dependencies import (
    get_book_repo,
    get_cache_port,
    get_container,
    get_file_storage,
    http_error,
    resolve_dep,
)
from presentation.api.schemas.book import (
    BookDetailOut,
    BookOut,
    DownloadOut,
    LicenseOut,
    SearchOut,
)
from presentation.api.tenant_deps import require_tenant_access
from shared.errors import AppError
from shared.ids import BookId, TenantId, UserId
from shared.tenant_context import TenantContext

logger = logging.getLogger("bayan.api.books")

router = APIRouter(prefix="/books", tags=["books"])

_DEFAULT_PAGE_SIZE = 20
_MAX_PAGE_SIZE = 50
_SEARCH_CACHE_TTL = 300  # 5 minutes

_VALID_SORT_VALUES = frozenset({"relevance", "newest", "views", "downloads"})


def _now() -> int:
    return int(time.time())


def _media_type_for(file_uri: str) -> str:
    lower = (file_uri or "").lower()
    if lower.endswith(".pdf"):
        return "application/pdf"
    if lower.endswith(".epub"):
        return "application/epub+zip"
    if lower.endswith(".txt"):
        return "text/plain"
    if lower.endswith((".zip", ".cbz")):
        return "application/zip"
    return "application/octet-stream"


# ── Dependency providers (entitled downloads, P1-3) ─────────────────────────


def get_download_token_service(container: object = Depends(get_container)) -> DownloadTokenService:
    return resolve_dep(container, DownloadTokenService, "DownloadTokenService")


def get_download_limit_enforcer(container: object = Depends(get_container)) -> DownloadLimitEnforcer:
    return resolve_dep(container, DownloadLimitEnforcer, "DownloadLimitEnforcer")


def get_issue_download_token_uc(container: object = Depends(get_container)) -> IssueDownloadTokenUseCase:
    return resolve_dep(container, IssueDownloadTokenUseCase, "IssueDownloadTokenUseCase")


# ── Endpoints ─────────────────────────────────────────────────────────────────


@router.get("/search", response_model=SearchOut)
async def search_books(
    # Declared BEFORE require_tenant_access so the JWT's tenant_id claim is on
    # request.state before the tenant is resolved. Without it, no dependency ever
    # populated request.state.tenant_id, so _enforce_tenant_access fell through
    # to the DEFAULT catalog for authenticated callers and a tenant's own books
    # were invisible (F-1 / F-P1-02). get_optional_user never raises, so
    # anonymous search keeps resolving exactly as before.
    _user: UserId | None = Depends(get_optional_user),
    _tenant: TenantId = Depends(require_tenant_access(allow_anonymous_header=True)),
    q: str | None = Query(None, description="Search query text (optional with category_id)."),
    category_id: int | None = Query(None, description="Filter by category id."),
    language: str | None = Query(None, description="Filter by language code."),
    year_from: int | None = Query(None, description="Filter by minimum publication year."),
    year_to: int | None = Query(None, description="Filter by maximum publication year."),
    page: int = Query(1, ge=1, description="Page number (1-based)."),
    page_size: int = Query(_DEFAULT_PAGE_SIZE, ge=1, le=_MAX_PAGE_SIZE, description="Results per page."),
    sort: str = Query("relevance", description="Sort order: relevance, newest, views, downloads."),
    book_repo: BookRepo = Depends(get_book_repo),
    cache: CachePort = Depends(get_cache_port),
) -> SearchOut:
    """Search or browse the library.

    Provide ``q`` for text search, ``category_id`` to browse a category,
    or both to filter search results by category.  Returns 422 when both
    ``q`` and ``category_id`` are empty.
    """
    query_text = (q or "").strip()
    has_query = bool(query_text)
    has_category = category_id is not None

    if not has_query and not has_category:
        raise HTTPException(
            status_code=422,
            detail={"detail": "Either 'q' or 'category_id' must be provided.", "code": "INVALID_INPUT"},
        )

    if sort not in _VALID_SORT_VALUES:
        valid = ", ".join(sorted(_VALID_SORT_VALUES))
        raise HTTPException(
            status_code=422,
            detail={"detail": f"Invalid sort value '{sort}'. Must be one of: {valid}.", "code": "INVALID_INPUT"},
        )

    search_dto = SearchQueryDTO.simple(
        query=query_text,
        intent=SearchIntent.BROAD,
        page=page,
        page_size=page_size,
        filter_category_id=str(category_id) if category_id is not None else None,
        filter_language=language,
        filter_year_from=year_from,
        filter_year_to=year_to,
        sort=sort,
    )

    # Build cache key from search parameters
    cache_key = hashlib.sha256(
        f"bs:{query_text}:{category_id}:{language}:{year_from}:{year_to}:{page}:{page_size}:{sort}".encode()
    ).hexdigest()[:32]

    # Check cache
    cached = await cache.get(f"book_search:{cache_key}")
    if cached is not None:
        try:
            return SearchOut.model_validate_json(cached)
        except Exception:
            logger.warning("[BooksRouter] Invalid cached search response — falling through to live query")

    result = await book_repo.search(search_dto)

    if result.is_err():
        err = result.unwrap_err()
        logger.warning("[API] /books/search failed: %s", err)
        raise http_error(err)

    paginated = result.unwrap()
    books = [BookOut.from_entity(b) for b in paginated.items]

    response = SearchOut(
        results=books,
        total=paginated.total,
        page=page,
        page_size=page_size,
        has_next=paginated.has_next,
    )

    # Store in cache (best-effort, don't fail on cache errors)
    try:
        await cache.set(f"book_search:{cache_key}", response.model_dump_json(), _SEARCH_CACHE_TTL)
    except Exception:
        logger.debug("[API] Failed to cache search results for key %s", cache_key)

    return response


@router.get("/{book_id}", response_model=BookDetailOut)
async def get_book(
    book_id: int,
    background_tasks: BackgroundTasks,
    # See search_books: the JWT tenant must be on request.state before
    # require_tenant_access resolves, or an owner's own book 404s because the
    # lookup falls back to the shared DEFAULT catalog.
    _user: UserId | None = Depends(get_optional_user),
    _tenant: TenantId = Depends(require_tenant_access(allow_anonymous_header=True)),
    book_repo: BookRepo = Depends(get_book_repo),
) -> BookDetailOut:
    """Fetch a single book by id.

    The book's ``views`` counter is incremented as a best-effort background
    task so the detail read returns immediately while the counter is bumped
    out-of-band (drives trending, the views sort, and the rating heuristic).
    """
    result = await book_repo.get_by_id(BookId(book_id))
    if result.is_err():
        raise http_error(result.unwrap_err(), detail=f"Book {book_id} not found.")

    background_tasks.add_task(_increment_views_best_effort, book_repo, BookId(book_id))
    return BookDetailOut.from_entity(result.unwrap())


async def _increment_views_best_effort(book_repo: BookRepo, book_id: BookId) -> None:
    """Increment a book's view counter, swallowing any error.

    Fire-and-forget: a failure to persist the counter must never affect the
    caller's response.  The increment runs in the request's background task
    after the response has been queued.
    """
    try:
        await book_repo.increment_views(book_id)
    except Exception:
        logger.debug("[BooksRouter] Failed to increment views for book %s", book_id)


@router.get("/{book_id}/license", response_model=LicenseOut)
async def get_book_license(
    book_id: int,
    # See search_books: the JWT tenant must be on request.state before
    # require_tenant_access resolves, or an owner's own book 404s.
    _user: UserId | None = Depends(get_optional_user),
    _tenant: TenantId = Depends(require_tenant_access(allow_anonymous_header=True)),
    book_repo: BookRepo = Depends(get_book_repo),
) -> LicenseOut:
    """Return the license metadata for a book.

    Returns 404 if the book is not found or has no ``license_type`` set.
    """
    result = await book_repo.get_by_id(BookId(book_id))
    if result.is_err():
        raise http_error(result.unwrap_err(), detail=f"Book {book_id} not found.")

    book = result.unwrap()

    if not book.license_type:
        raise HTTPException(
            status_code=404,
            detail={"detail": "No license information available for this book.", "code": "NOT_FOUND"},
        )

    return LicenseOut(
        book_id=int(book.id),
        license_type=book.license_type,
        license_url=book.license_url,
    )


@router.get("/{book_id}/download", response_model=DownloadOut, response_model_exclude_none=True)
async def get_download_url(
    book_id: int,
    request: Request,
    current_user: UserId = Depends(get_current_user),
    uc: IssueDownloadTokenUseCase = Depends(get_issue_download_token_uc),
) -> DownloadOut:
    """Issue an entitled, expiring download link for a book.

    Any authenticated user may download (the library is open), but the returned
    ``download_url`` is a short-lived, signed storage-proxy URL scoped to the
    caller and the book — not an unsigned public object URL.  It expires after a
    few seconds/minutes and can be revoked.

    Books that only carry a legacy Telegram reference (no ``file_url``) are not
    downloadable through the API and yield 404 until backfilled to storage.
    """
    result = await uc(
        IssueDownloadTokenInput(
            user_id=current_user,
            book_id=book_id,
            tenant_id=getattr(request.state, "tenant_id", None),
        )
    )
    if result.is_err():
        err = result.unwrap_err()
        if err == AppError.NOT_FOUND:
            raise HTTPException(
                status_code=404,
                detail={
                    "detail": "No downloadable file is available for this book via the API.",
                    "code": "NOT_FOUND",
                },
            )
        raise http_error(err)

    issued = result.unwrap()
    base = str(request.base_url).rstrip("/")
    proxy_url = f"{base}/books/{int(issued.book_id)}/download-file"

    return DownloadOut(
        book_id=int(issued.book_id),
        title=issued.title,
        download_url=proxy_url,
        token=issued.download_token,
        expires_in=issued.expires_at - _now(),
        file_size_mb=issued.file_size_mb,
    )


@router.get("/{book_id}/download-file")
async def download_file(
    book_id: int,
    request: Request,
    x_download_token: str | None = Header(default=None, alias="X-Download-Token"),
    token_service: DownloadTokenService = Depends(get_download_token_service),
    limit_enforcer: DownloadLimitEnforcer = Depends(get_download_limit_enforcer),
    book_repo: BookRepo = Depends(get_book_repo),
    file_storage: FileStoragePort = Depends(get_file_storage),
):
    """Storage proxy: stream a book's file bytes to an entitled caller.

    Validates the signed token, then — and only after the book and its
    object both exist (F7) — consumes one unit of the caller's download
    quota and streams the object bytes chunk-by-chunk without materialising
    them in memory (F4).  Rejects expired/revoked/invalid tokens (401),
    token/book mismatches (403), missing books/files (404), and over-quota
    callers (429).  A raw storage URL is never returned — only bytes flow
    through this proxy (F3).

    The signed token MUST travel in the ``X-Download-Token`` header (L-3 /
    R12): there is no ``?token=…`` query form, so a token can never appear in
    a URL query string and cannot leak through access logs or proxies.  A
    bare unauthenticated fetch of this URL is rejected with 401.
    """
    download_token = (x_download_token or "").strip()
    if not download_token:
        raise HTTPException(
            status_code=401,
            detail={
                "detail": "Download token is missing. Send it in the X-Download-Token header.",
                "code": "TOKEN_INVALID",
            },
        )
    verified = await token_service.verify(download_token)
    if verified.status is not DownloadTokenStatus.VALID or verified.token is None:
        expired = verified.status is DownloadTokenStatus.EXPIRED
        raise HTTPException(
            status_code=401,
            detail={
                "detail": "Download token is missing, expired, or invalid.",
                "code": "TOKEN_EXPIRED" if expired else "TOKEN_INVALID",
            },
        )

    claims = verified.token
    if int(claims.book_id) != book_id:
        raise HTTPException(
            status_code=403,
            detail={"detail": "Token does not match the requested book.", "code": "PERMISSION_DENIED"},
        )

    result = await book_repo.get_by_id(BookId(book_id))
    if result.is_err():
        raise http_error(result.unwrap_err(), detail=f"Book {book_id} not found.")
    book = result.unwrap()
    if not book.file_url:
        raise HTTPException(
            status_code=404,
            detail={"detail": "No downloadable file is available for this book.", "code": "NOT_FOUND"},
        )

    # L-4: tenant isolation of the download proxy.  A token issued under one
    # tenant must never serve a book owned by another tenant, so the transfer
    # is rejected whenever the book's tenant mismatches either the tenant the
    # token was issued for or the tenant the caller is currently acting as.
    book_tenant = str(book.tenant_id)
    if claims.tenant_id is not None and book_tenant != str(claims.tenant_id):
        raise HTTPException(
            status_code=403,
            detail={
                "detail": "Book is not available in the requested tenant.",
                "code": "PERMISSION_DENIED",
            },
        )
    current_tenant = TenantContext.get()
    if current_tenant is not None and book_tenant != str(current_tenant):
        raise HTTPException(
            status_code=403,
            detail={
                "detail": "Book is not available in the requested tenant.",
                "code": "PERMISSION_DENIED",
            },
        )

    # Resolve the stream first (F7): a missing/unreadable object is NOT
    # counted against the caller's quota.  Adapters surface existence and
    # size-cap errors before returning the chunk iterator.
    data_result = await file_storage.fetch_file(claims.file_uri, stream=True)
    if data_result.is_err():
        raise http_error(data_result.unwrap_err(), detail="Failed to read the requested file.")

    if not await limit_enforcer.try_consume(claims.user_id):
        raise HTTPException(
            status_code=429,
            detail={
                "detail": "Download limit reached for the current window. Try again later.",
                "code": "QUOTA_EXCEEDED",
            },
        )

    payload = data_result.unwrap()
    if isinstance(payload, (bytes, bytearray)):
        body: Iterable[bytes] | AsyncIterator[bytes] = iter([bytes(payload)])
    else:
        body = payload

    filename = f"book-{book_id}.pdf"
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
    media_type = _media_type_for(book.file_url)
    return StreamingResponse(
        body,
        media_type=media_type,
        headers=headers,
    )
