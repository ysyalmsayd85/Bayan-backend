"""Use Case: Upload a chat message image.

application/use_cases/chat/upload_chat_image_uc.py
──────────────────────────────────────────────────
Validates the payload (MIME sniffing + bounded size + dimension parsing
without Pillow), stores the file via ``FileStoragePort`` under
``chat/{user_id}/{uuid}{ext}`` and returns the frontend's ``ChatImage``
contract: ``{id, url, width, height, alt}``.
"""

from __future__ import annotations

import logging
import struct
import uuid

from application.dto.chat_dto import UploadChatImageInput, UploadChatImageOutput
from application.ports.external.file_storage_port import FileStoragePort
from shared.errors import AppError
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)

_MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10MB
_ALLOWED_MIMES = {"image/png", "image/jpeg", "image/webp", "image/gif"}
_ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}

_MIME_BY_EXT = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}


class UploadChatImageUseCase:
    def __init__(self, file_storage: FileStoragePort) -> None:
        self._file_storage = file_storage

    async def __call__(self, dto: UploadChatImageInput) -> Result[UploadChatImageOutput, AppError]:
        if not dto.file_data:
            return Err(AppError.INVALID_INPUT)
        if len(dto.file_data) > _MAX_IMAGE_BYTES:
            return Err(AppError.FILE_TOO_LARGE)

        ext = _get_extension(dto.filename)
        if ext not in _ALLOWED_EXTENSIONS:
            return Err(AppError.INVALID_INPUT)

        mime = _MIME_BY_EXT.get(ext)
        detected = _detect_mime(dto.file_data)
        if detected and detected != mime:
            return Err(AppError.INVALID_INPUT)
        if not detected and mime not in _ALLOWED_MIMES:
            return Err(AppError.INVALID_INPUT)
        resolved_mime = detected or mime
        if resolved_mime is None:
            return Err(AppError.INVALID_INPUT)
        mime = resolved_mime

        width, height = _image_dimensions(dto.file_data, mime)

        image_id = str(uuid.uuid4())
        object_key = f"chat/{dto.user_id}/{image_id}{ext}"
        save_result = await self._file_storage.save_file(
            file_data=dto.file_data,
            extension=ext,
            object_key=object_key,
        )
        if save_result.is_err():
            return Err(save_result.unwrap_err())

        file_uri = save_result.unwrap()
        url_result = await self._file_storage.get_public_url(file_uri)
        url = file_uri if url_result.is_err() else url_result.unwrap()

        return Ok(
            UploadChatImageOutput(
                id=image_id,
                url=url,
                width=width,
                height=height,
                alt=dto.filename,
                mime_type=mime,
            )
        )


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
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    return ""


def _image_dimensions(data: bytes, mime: str) -> tuple[int | None, int | None]:
    """Return ``(width, height)`` from image headers — no Pillow dependency."""
    try:
        if mime == "image/png" and data[:8] == b"\x89PNG\r\n\x1a\n":
            # IHDR at offset 8: length(4) type(4) width(4) height(4)
            return struct.unpack(">II", data[16:24])
        if mime == "image/gif" and data[:6] in (b"GIF87a", b"GIF89a"):
            return struct.unpack("<HH", data[6:10])
        if mime == "image/webp" and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            vp8 = data[12:16]
            if vp8 == b"VP8 ":
                # VP8 lossy: 3-byte frame tag(16:19) + start code(19:22),
                # then 14-bit little-endian width(22:24)/height(24:26).
                w, h = struct.unpack("<HH", data[22:26])
                return w & 0x3FFF, h & 0x3FFF
            if vp8 in (b"VP8L", b"VP8X"):
                if vp8 == b"VP8L":
                    # 1-byte signature(16) then packed 14-bit w/h at 17:21.
                    bits = struct.unpack("<I", data[17:21])[0]
                    return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
                # VP8X: 4-byte flags(16:20) then 24-bit canvas dims at 24:30.
                raw = data[24:30]
                w = raw[0] | (raw[1] << 8) | (raw[2] << 16)
                h = raw[3] | (raw[4] << 8) | (raw[5] << 16)
                return w + 1, h + 1
            return None, None
        if mime == "image/jpeg" and data[:2] == b"\xff\xd8":
            return _jpeg_dimensions(data)
    except (struct.error, IndexError, ValueError):
        logger.debug("[UploadChatImage] dimension parse failed — returning None")
    return None, None


def _jpeg_dimensions(data: bytes) -> tuple[int | None, int | None]:
    """Scan JPEG segments for a SOF marker carrying width/height."""
    i = 2
    length = len(data)
    while i + 9 < length:
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        seg_len = struct.unpack(">H", data[i + 2 : i + 4])[0]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            return struct.unpack(">HH", data[i + 5 : i + 9])
        i += 2 + seg_len
    return None, None
