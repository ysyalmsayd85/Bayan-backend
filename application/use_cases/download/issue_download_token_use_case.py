"""Issue a short-lived, entitled download token for a book (P1-3).

application/use_cases/download/issue_download_token_use_case.py
──────────────────────────────────────────────────────────────────────────────

Implements the *entitled, expiring downloads* requirement:

* Any **authenticated** user may request a download (the library is open), but
  the response exposes no unsigned public URL.  Instead the use case returns a
  **signed, per-user, short-lived token** bound to the book and its exact
  object handle, plus a proxy URL the client calls to actually stream the file
  bytes.

* The legacy public/presigned URL path (``get_public_url`` /
  ``legacy_download_url``) was deleted in Phase 4 — the entitled token flow is
  the only path to the object bytes.

The proxy URL is opaque to the client — it is constructed by the presentation
layer from the returned ``token``.
"""

from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.book_repo import BookRepo
from application.services.download_token_service import DownloadTokenService
from shared.errors import AppError
from shared.ids import BookId, TenantId, UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class IssueDownloadTokenInput:
    user_id: UserId
    book_id: int
    tenant_id: TenantId | None = None


@dataclass(frozen=True)
class IssueDownloadTokenOutput:
    book_id: int
    title: str
    download_token: str
    token_jti: str
    expires_at: int
    file_size_mb: float


class IssueDownloadTokenUseCase:
    """Issue a signed, short-lived download token for an authenticated user."""

    def __init__(
        self,
        book_repo: BookRepo,
        token_service: DownloadTokenService,
    ) -> None:
        self._book_repo = book_repo
        self._token_service = token_service

    async def __call__(self, input_dto: IssueDownloadTokenInput) -> Result[IssueDownloadTokenOutput, AppError]:
        result = await self._book_repo.get_by_id(BookId(input_dto.book_id))
        if result.is_err():
            return Err(result.unwrap_err())
        book = result.unwrap()

        if not book.file_url:
            return Err(AppError.NOT_FOUND)

        token, jti, expires_at = self._token_service.issue(
            user_id=input_dto.user_id,
            book_id=BookId(book.id),
            file_uri=book.file_url,
            tenant_id=input_dto.tenant_id,
        )

        return Ok(
            IssueDownloadTokenOutput(
                book_id=int(book.id),
                title=book.title,
                download_token=token,
                token_jti=jti,
                expires_at=expires_at,
                file_size_mb=book.file_size_mb,
            )
        )
