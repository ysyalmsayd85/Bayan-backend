"""Use Case: Upload a user avatar.

Phase 3.4 — POST /users/me/avatar
"""

from __future__ import annotations

import logging
import mimetypes
from dataclasses import dataclass

from application.ports.external.file_storage_port import FileStoragePort
from application.ports.repositories.user_repo import UserRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)

_MAX_AVATAR_BYTES = 5 * 1024 * 1024  # 5MB
_ALLOWED_MIMES = {"image/png", "image/jpeg", "image/webp"}
_ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}


@dataclass(frozen=True, slots=True, kw_only=True)
class UploadAvatarInput:
    user_id: UserId
    file_data: bytes
    filename: str


@dataclass(frozen=True, slots=True, kw_only=True)
class UploadAvatarOutput:
    avatar_url: str


class UploadAvatarUseCase:
    """Validate, store, and set the user's avatar."""

    def __init__(
        self,
        user_repo: UserRepo,
        file_storage: FileStoragePort,
    ) -> None:
        self._user_repo = user_repo
        self._file_storage = file_storage

    async def __call__(
        self,
        input_dto: UploadAvatarInput,
    ) -> Result[UploadAvatarOutput, AppError]:
        if len(input_dto.file_data) > _MAX_AVATAR_BYTES:
            return Err(AppError.FILE_TOO_LARGE)

        ext = _get_extension(input_dto.filename)
        if ext not in _ALLOWED_EXTENSIONS:
            return Err(AppError.INVALID_INPUT)

        mime = mimetypes.guess_type(input_dto.filename)[0] or ""
        if mime not in _ALLOWED_MIMES:
            # Try to detect from magic bytes
            detected = _detect_mime(input_dto.file_data)
            if detected not in _ALLOWED_MIMES:
                return Err(AppError.INVALID_INPUT)
            mime = detected

        # Strip EXIF by re-encoding (for JPEG/PNG — WebP EXIF is minimal)
        # For simplicity, store as-is; EXIF stripping is a nice-to-have

        object_key = f"avatars/{input_dto.user_id}/{input_dto.filename}"
        save_result = await self._file_storage.save_file(
            file_data=input_dto.file_data,
            extension=ext,
            object_key=object_key,
        )
        if save_result.is_err():
            return Err(save_result.unwrap_err())

        file_uri = save_result.unwrap()

        url_result = await self._file_storage.get_public_url(file_uri)
        avatar_url = file_uri if url_result.is_err() else url_result.unwrap()

        user_result = await self._user_repo.get_by_id(input_dto.user_id)
        if user_result.is_err():
            return Err(user_result.unwrap_err())
        user = user_result.unwrap()

        updated = user.with_avatar_url(avatar_url)
        save_user = await self._user_repo.save(updated)
        if save_user.is_err():
            return Err(save_user.unwrap_err())

        return Ok(UploadAvatarOutput(avatar_url=avatar_url))


def _get_extension(filename: str) -> str:
    dot = filename.rfind(".")
    if dot == -1:
        return ""
    return filename[dot:].lower()


def _detect_mime(data: bytes) -> str:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:2] == b"\xff\xd8":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return ""
