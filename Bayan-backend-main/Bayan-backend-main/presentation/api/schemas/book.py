"""Book-related Pydantic boundary models."""

from __future__ import annotations

from pydantic import BaseModel, Field

from domain.entities.book import Book


class BookOut(BaseModel):
    """Public representation of a Book."""

    id: int
    title: str
    author: str
    description: str = ""
    category_id: int | None = None
    category_name: str | None = None
    tags: list[str] = Field(default_factory=list)
    pub_year: int | None = None
    file_url: str | None = None
    cover_url: str | None = None
    has_file: bool = False
    file_size_mb: float = 0.0
    views: int = 0
    downloads: int = 0
    rating: float | None = None
    source_url: str | None = None
    license_type: str | None = None
    license_url: str | None = None
    provenance: str | None = None
    tenant_id: str | None = None
    added_at: str | None = None

    @classmethod
    def from_entity(cls, book: Book) -> BookOut:
        """Build a BookOut from a Book domain entity."""
        views = book.views or 0
        downloads = book.downloads or 0
        popularity = min(5.0, (downloads * 0.3 + views * 0.05))
        return cls(
            id=int(book.id),
            title=book.title,
            author=book.author,
            description=book.description,
            category_id=book.category_id,
            tags=book.tag_list,
            pub_year=book.pub_year,
            file_url=book.file_url,
            cover_url=book.cover_url,
            has_file=book.has_file,
            file_size_mb=book.file_size_mb,
            views=views,
            downloads=downloads,
            rating=round(popularity, 1) if popularity > 0 else None,
            source_url=book.source_url,
            license_type=book.license_type,
            license_url=book.license_url,
            provenance=book.provenance_source,
            tenant_id=str(book.tenant_id) if book.tenant_id else None,
            added_at=book.added_at.isoformat() if book.added_at else None,
        )


class SearchOut(BaseModel):
    """Result envelope for GET /books/search."""

    results: list[BookOut] = Field(default_factory=list)
    total: int = 0
    page: int = 1
    page_size: int = 20
    has_next: bool = False
    from_scraper: bool = False


class BookDetailOut(BaseModel):
    """Result of GET /books/{id} — a single book."""

    id: int
    title: str
    author: str
    description: str = ""
    category_id: int | None = None
    category_name: str | None = None
    tags: list[str] = Field(default_factory=list)
    pub_year: int | None = None
    file_url: str | None = None
    cover_url: str | None = None
    has_file: bool = False
    file_size_mb: float = 0.0
    views: int = 0
    downloads: int = 0
    rating: float | None = None
    source_url: str | None = None
    license_type: str | None = None
    license_url: str | None = None
    provenance: str | None = None
    tenant_id: str | None = None
    added_at: str | None = None

    @classmethod
    def from_entity(cls, book: Book) -> BookDetailOut:
        views = book.views or 0
        downloads = book.downloads or 0
        popularity = min(5.0, (downloads * 0.3 + views * 0.05))
        return cls(
            id=int(book.id),
            title=book.title,
            author=book.author,
            description=book.description,
            category_id=book.category_id,
            tags=book.tag_list,
            pub_year=book.pub_year,
            file_url=book.file_url,
            cover_url=book.cover_url,
            has_file=book.has_file,
            file_size_mb=book.file_size_mb,
            views=views,
            downloads=downloads,
            rating=round(popularity, 1) if popularity > 0 else None,
            source_url=book.source_url,
            license_type=book.license_type,
            license_url=book.license_url,
            provenance=book.provenance_source,
            tenant_id=str(book.tenant_id) if book.tenant_id else None,
            added_at=book.added_at.isoformat() if book.added_at else None,
        )


class BookUpdateIn(BaseModel):
    """Admin input for editing a book's metadata (all fields optional).

    ``None`` fields are left unchanged.  ``pub_year`` / ``category_id`` /
    ``cover_url`` use ``None`` to mean "clear to null" for explicit updates.
    """

    title: str | None = None
    author: str | None = None
    description: str | None = None
    tags: list[str] | None = None
    pub_year: int | None = None
    category_id: int | None = None
    cover_url: str | None = None


class BookUpdateOut(BaseModel):
    """Result of PUT /admin/books/{id}."""

    book: BookOut
    changes: dict[str, dict[str, object]] = Field(default_factory=dict)


class DownloadOut(BaseModel):
    """Result of GET /books/{id}/download — an entitled, expiring download link.

    ``download_url`` is a short-lived, signed storage-proxy URL scoped to the
    authenticated user and the requested book.  It expires after
    ``expires_in`` seconds and can be revoked before then.  A raw public /
    presigned object URL is never exposed (legacy ``legacy_download_url`` was
    removed in Phase 4).
    """

    book_id: int
    title: str
    download_url: str
    token: str
    expires_in: int = 300
    file_size_mb: float = 0.0


class LicenseOut(BaseModel):
    """Result of GET /books/{id}/license — license metadata."""

    book_id: int
    license_type: str
    license_url: str | None = None
