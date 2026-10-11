"""Book-request Pydantic boundary models."""

from __future__ import annotations

from pydantic import BaseModel, Field

from domain.entities.book_request import BookRequest


class RequestCreate(BaseModel):
    """Body for POST /requests.

    For existing-book requests send ``book_id`` (and optionally
    ``title``/``author``/``notes`` as hints to the harvester).  For
    free-form requests (D7) send at least ``title`` and omit ``book_id``.
    """

    book_id: int | None = Field(default=None, description="Existing book id (null for free-form).")
    title: str = Field(default="", description="Free-form book title.")
    author: str = Field(default="", description="Free-form book author.")
    notes: str = Field(default="", description="User notes / description of the request.")


class RequestOut(BaseModel):
    """Public representation of a BookRequest (D7/D8/D9)."""

    request_id: str
    user_id: str
    book_id: int | None = None
    title: str = ""
    author: str = ""
    notes: str = ""
    status: str
    requested_at: str | None = None
    is_new: bool | None = None

    @classmethod
    def from_entity(cls, req: BookRequest, *, is_new: bool | None = None) -> RequestOut:
        """Build a RequestOut from a BookRequest domain entity."""
        return cls(
            request_id=str(req.id),
            user_id=str(req.user_id),
            book_id=int(req.book_id) if req.book_id is not None else None,
            title=req.title,
            author=req.author,
            notes=req.notes,
            status=req.status.value,
            requested_at=req.requested_at.isoformat() if req.requested_at else None,
            is_new=is_new,
        )


class RequestListOut(BaseModel):
    """Paginated response for GET /requests (D8)."""

    requests: list[RequestOut]
    total: int
