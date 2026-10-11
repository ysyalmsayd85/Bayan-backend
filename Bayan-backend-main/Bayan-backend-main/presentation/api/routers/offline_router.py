"""presentation/api/routers/offline_router.py.

──────────────────────────────────────────────────────────────────────────────
HTTP router for the offline reading download + sync protocol (F4).

Endpoints
─────────
GET    /offline/downloads              — list a user's active offline packages
POST   /offline/downloads/{book_id}    — download a book for offline reading
DELETE /offline/downloads/{book_id}    — remove a book from the offline library
POST   /offline/downloads/{book_id}/open — mark an offline book as opened

The actual file bytes are streamed by the existing storage proxy
(``GET /books/{book_id}/download-file``) — this router issues the
signed token.

R12 (FIX PLAN §2.7) — no tokens in URLs: the emitted ``download_url`` is the
bare storage-proxy URL with NO query parameters; the short-lived signed token
travels in the response body (``download_token``) and must be presented in the
``X-Download-Token`` header (the ``?token=`` query form is rejected by
``books_router.download_file``), so nothing token-shaped can leak through
proxy/access-log URL logging.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from application.use_cases.offline.download_book_uc import (
    DownloadBookInput,
    DownloadBookUseCase,
)
from application.use_cases.offline.list_downloads_uc import (
    ListDownloadsInput,
    ListDownloadsUseCase,
)
from application.use_cases.offline.remove_download_uc import (
    RemoveDownloadInput,
    RemoveDownloadUseCase,
)
from application.use_cases.offline.toggle_open_uc import MarkOpenedInput, MarkOpenedUseCase
from presentation.api.auth_deps import get_current_user
from presentation.api.dependencies import get_container, http_error, resolve_dep
from presentation.api.schemas.offline import (
    DownloadBookBody,
    DownloadBookOut,
    MarkOpenedBody,
    OfflineBookOut,
    OfflineListOut,
)
from shared.errors import AppError
from shared.ids import UserId

logger = logging.getLogger("bayan.api.offline")

router = APIRouter(prefix="/offline", tags=["offline"])


# ── Dependency providers ────────────────────────────────────────────────────


def get_download_book_uc(container: object = Depends(get_container)) -> DownloadBookUseCase:
    return resolve_dep(container, DownloadBookUseCase, "DownloadBookUseCase")


def get_list_downloads_uc(container: object = Depends(get_container)) -> ListDownloadsUseCase:
    return resolve_dep(container, ListDownloadsUseCase, "ListDownloadsUseCase")


def get_remove_download_uc(container: object = Depends(get_container)) -> RemoveDownloadUseCase:
    return resolve_dep(container, RemoveDownloadUseCase, "RemoveDownloadUseCase")


def get_mark_opened_uc(container: object = Depends(get_container)) -> MarkOpenedUseCase:
    return resolve_dep(container, MarkOpenedUseCase, "MarkOpenedUseCase")


# ── Endpoints ───────────────────────────────────────────────────────────────


@router.get("/downloads", response_model=OfflineListOut)
async def list_downloads(
    device_id: str | None = Query(None, max_length=128),
    current_user: UserId = Depends(get_current_user),
    uc: ListDownloadsUseCase = Depends(get_list_downloads_uc),
) -> OfflineListOut:
    result = await uc(ListDownloadsInput(user_id=current_user, device_id=device_id))
    if result.is_err():
        raise http_error(result.unwrap_err())

    items = result.unwrap().items
    downloads = [
        OfflineBookOut(
            id=item.download.book_id,
            title=item.title,
            author=item.author,
            cover_url=item.cover_url,
            book_hash=item.download.book_hash,
            file_size_mb=item.file_size_mb,
            status=item.download.status,
            device_id=item.download.device_id,
            downloaded_at=item.download.downloaded_at,
            last_opened_at=item.download.last_opened_at,
        )
        for item in items
    ]
    return OfflineListOut(downloads=downloads, total=len(downloads))


@router.post("/downloads/{book_id}", response_model=DownloadBookOut, status_code=201)
async def download_offline(
    book_id: int,
    body: DownloadBookBody,
    request: Request,
    current_user: UserId = Depends(get_current_user),
    uc: DownloadBookUseCase = Depends(get_download_book_uc),
) -> DownloadBookOut:
    result = await uc(
        DownloadBookInput(
            user_id=current_user,
            book_id=book_id,
            device_id=body.device_id,
            tenant_id=getattr(request.state, "tenant_id", None),
        )
    )
    if result.is_err():
        err = result.unwrap_err()
        if err == AppError.NOT_FOUND:
            raise HTTPException(
                status_code=404,
                detail={"detail": "No downloadable file is available for this book via the API.", "code": "NOT_FOUND"},
            )
        raise http_error(err)

    issued = result.unwrap()
    base = str(request.base_url).rstrip("/")
    # R12: the URL is token-free — the client attaches the token via the
    # X-Download-Token header (books_router.download_file), so no credential
    # ever lands in a query string / access log.
    download_url = f"{base}/books/{int(issued.book_id)}/download-file"

    return DownloadBookOut(
        book_id=int(issued.book_id),
        title=issued.title,
        author=issued.author,
        cover_url=issued.cover_url,
        book_hash=issued.book_hash,
        file_size_mb=issued.file_size_mb,
        status=issued.status,
        downloaded_at=issued.downloaded_at,
        download_url=download_url,
        download_token=issued.download_token,
        expires_in=issued.expires_in,
    )


@router.delete("/downloads/{book_id}", status_code=200)
async def remove_download(
    book_id: int,
    device_id: str = Query(..., min_length=1, max_length=128),
    current_user: UserId = Depends(get_current_user),
    uc: RemoveDownloadUseCase = Depends(get_remove_download_uc),
) -> dict:
    result = await uc(RemoveDownloadInput(user_id=current_user, book_id=book_id, device_id=device_id))
    if result.is_err():
        raise http_error(result.unwrap_err())
    return {"ok": True}


@router.post("/downloads/{book_id}/open", status_code=200)
async def mark_opened(
    book_id: int,
    body: MarkOpenedBody,
    current_user: UserId = Depends(get_current_user),
    uc: MarkOpenedUseCase = Depends(get_mark_opened_uc),
) -> dict:
    result = await uc(MarkOpenedInput(user_id=current_user, book_id=book_id, device_id=body.device_id))
    if result.is_err():
        err = result.unwrap_err()
        if err == AppError.NOT_FOUND:
            raise HTTPException(
                status_code=404,
                detail={"detail": "No active offline download exists for this book/device.", "code": "NOT_FOUND"},
            )
        raise http_error(err)
    return {"ok": True}
