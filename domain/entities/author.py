"""Pure domain entity for authors.

domain/entities/author.py
────────────────────────────────────────────────────────────────
Represents a normalized author in the library's ``authors`` table.

Previously ``books.author`` was an unstructured free-text column, so the
same writer was stored verbatim on every book (no dedup, no identity, no
lookup).  F3 introduces a dedicated ``Author`` aggregate backed by the
``authors`` table; ``books.author_id`` references it while the legacy
``books.author`` string is kept denormalized for FTS/display compatibility.

Only stdlib: dataclasses, typing, datetime
Shared layer: shared.ids, shared.time_utils
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from shared.ids import AuthorId, TenantId
from shared.time_utils import utc_now


@dataclass(frozen=True, slots=True, kw_only=True)
class Author:
    """An immutable snapshot of a single author in the catalogue.

    The ``name`` is the canonical display name as entered in the library;
    the persistence layer is responsible for normalizing it (trimming) so
    distinct casings of the same name collapse onto one row.
    """

    # ── Tenant ────────────────────────────────────────────────────────
    tenant_id: TenantId

    # ── Identity ──────────────────────────────────────────────────────
    id: AuthorId

    # ── Core bibliographic fields ─────────────────────────────────────
    name: str
    bio: str | None = None

    # ── Timestamps ────────────────────────────────────────────────────
    created_at: datetime = field(default_factory=utc_now)

    # ── Domain queries ────────────────────────────────────────────────

    @property
    def normalized_name(self) -> str:
        """The persistence key used to deduplicate author rows."""
        return self.name.strip()

    def __repr__(self) -> str:
        return f"Author(id={self.id!r}, name={self.name!r})"

    def __str__(self) -> str:
        return self.name
