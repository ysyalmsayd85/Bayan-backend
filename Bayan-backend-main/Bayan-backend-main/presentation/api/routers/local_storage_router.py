"""presentation/api/routers/local_storage_router.py.

Local-mode upload receiver.

BAYAN MIGRATION: when ``STORAGE_BACKEND=local`` the browser-based bulk-upload
flow cannot presign an R2 URL, so ``LocalStorageAdapter.generate_presigned_upload_url``
emits a URL that points back at this endpoint.  This router accepts the PUT'd
bytes and persists them via the ``FileStoragePort`` (which applies the same
path-traversal and size guards as every other write path).  It is registered
ONLY when ``STORAGE_BACKEND=local`` — in R2 mode the bytes never touch the
FastAPI server and this router is not mounted.
"""

from __future__ import annotations

import logging
from typing import Annotated, Final

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from application.ports.external.file_storage_port import FileStoragePort
from config.settings import get_settings
from presentation.api.deps_core import get_file_storage
from shared.errors import AppError

logger = logging.getLogger("bayan.api.local_storage")

router = APIRouter(
    prefix="/internal/storage",
    tags=["internal-storage"],
)

_CHUNK_SIZE: Final[int] = 1_048_576


async def _read_bounded_body(request: Request, max_bytes: int) -> bytes:
    """Read the request body in bounded chunks, refusing anything oversized."""
    chunks: list[bytes] = []
    total = 0
    declared = request.headers.get("content-length")
    if declared:
        try:
            if int(declared) > max_bytes:
                raise HTTPException(status_code=413, detail="Upload exceeds maximum size.")
        except ValueError:
            pass
    async for chunk in request.stream():
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(status_code=413, detail="Upload exceeds maximum size.")
        chunks.append(chunk)
    return b"".join(chunks)


@router.put("/upload/{object_key:path}")
async def local_upload(
    object_key: str,
    request: Request,
    file_storage: Annotated[FileStoragePort, Depends(get_file_storage)],
) -> JSONResponse:
    """Persist a browser-uploaded book file to local storage."""
    if not object_key.strip("/"):
        raise HTTPException(status_code=400, detail="object_key is required.")

    max_bytes = get_settings().MAX_UPLOAD_BYTES
    body = await _read_bounded_body(request, max_bytes)
    if not body:
        raise HTTPException(status_code=400, detail="Upload body is empty.")

    extension = object_key.rsplit(".", 1)[-1].lower() if "." in object_key else "dat"

    result = await file_storage.save_file(file_data=body, extension=extension, object_key=object_key)
    if result.is_err():
        err = result.unwrap_err()
        logger.error("local_upload failed key=%s err=%s", object_key, err)
        if err in (AppError.INVALID_ARGUMENT, AppError.INVALID_INPUT):
            raise HTTPException(status_code=400, detail=f"Upload rejected: {err.name}")
        raise HTTPException(status_code=500, detail="Storage write failed.")

    logger.info("local_upload stored key=%s bytes=%d", object_key, len(body))
    return JSONResponse({"object_key": object_key, "status": "ok", "bytes": len(body)})
