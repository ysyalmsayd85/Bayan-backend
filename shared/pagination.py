"""Value objects for offset-based pagination.

Design notes:
  - Both classes are frozen dataclasses — immutable, hashable, safe as dict keys.
  - Generic ``Paginated[T]`` works with any item type.
  - ``Page`` is the request side; ``Paginated[T]`` is the response side.
  - Zero external dependencies — stdlib only.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from typing import Generic, TypeVar

__all__ = ["Page", "Paginated", "clamp_limit", "clamp_offset"]

T = TypeVar("T")

# ── Constants ─────────────────────────────────────────────────
_DEFAULT_LIMIT: int = 25
_MAX_LIMIT: int = 100


# ── Boundary clamping (R30) ────────────────────────────────────
# Every list endpoint normalizes caller-supplied pagination through these two
# helpers so a hostile `limit`/`offset` can never reach a repository as an
# unbounded LIMIT/OFFSET. The documented caps are the shared ``_MAX_LIMIT``
# (100) for ``limit`` and ``0`` as the floor for ``offset``.


def clamp_limit(limit: int, *, default: int = _DEFAULT_LIMIT, maximum: int = _MAX_LIMIT) -> int:
    """Clamp a caller-supplied list ``limit`` into ``[1, maximum]``.

    Non-integer / missing values fall back to *default*; oversized values are
    capped at *maximum* so a crafted ``limit=999999`` degrades to a bounded
    page instead of a full-table scan.
    """
    try:
        value = int(limit)
    except (TypeError, ValueError):
        return default
    return max(1, min(value, maximum))


def clamp_offset(offset: int) -> int:
    """Clamp a caller-supplied list ``offset`` to ``>= 0``."""
    try:
        value = int(offset)
    except (TypeError, ValueError):
        return 0
    return max(0, value)


# ── Page (request) ────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Page:
    """Describes *which* slice of a result-set the caller wants.

    Parameters
    ----------
    limit:
        Maximum number of items to return.  Clamped to
        ``[1, MAX_LIMIT]`` at construction time.
    offset:
        Zero-based starting position in the full result-set.
        Must be ≥ 0.

    Examples
    --------
    >>> Page()               # first page with default limit
    Page(limit=25, offset=0)
    >>> Page(limit=10, offset=50)   # third page of size-10
    Page(limit=10, offset=50)

    """

    limit: int = field(default=_DEFAULT_LIMIT)
    offset: int = field(default=0)

    # Exposed as class-level constants so callers can introspect them.
    DEFAULT_LIMIT: int = field(default=_DEFAULT_LIMIT, init=False, repr=False, compare=False)
    MAX_LIMIT: int = field(default=_MAX_LIMIT, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        """Validate limit and offset after initialisation."""
        if not isinstance(self.limit, int) or isinstance(self.limit, bool):
            raise TypeError(f"Page.limit must be an int, got {type(self.limit).__name__!r}")
        if not isinstance(self.offset, int) or isinstance(self.offset, bool):
            raise TypeError(f"Page.offset must be an int, got {type(self.offset).__name__!r}")
        if self.limit < 1:
            raise ValueError(f"Page.limit must be ≥ 1, got {self.limit}")
        if self.limit > _MAX_LIMIT:
            # Use object.__setattr__ because the dataclass is frozen.
            object.__setattr__(self, "limit", _MAX_LIMIT)
        if self.offset < 0:
            raise ValueError(f"Page.offset must be ≥ 0, got {self.offset}")

    # ── Convenience constructors ──────────────────────────────

    @classmethod
    def first(cls, limit: int = _DEFAULT_LIMIT) -> Page:
        """Return the first page for a given *limit*."""
        return cls(limit=limit, offset=0)

    def next(self) -> Page:
        """Return a :class:`Page` pointing to the *next* slice.

        The caller is responsible for checking :attr:`Paginated.has_next`
        before calling this; advancing past the last page is valid at the
        ``Page`` level and the repository will simply return an empty
        ``items`` list.
        """
        return Page(limit=self.limit, offset=self.offset + self.limit)

    def prev(self) -> Page:
        """Return a :class:`Page` pointing to the *previous* slice.

        Clamps to ``offset=0`` if already on the first page, so it is
        always safe to call without a bounds check.
        """
        return Page(limit=self.limit, offset=max(0, self.offset - self.limit))

    @property
    def page_number(self) -> int:
        """1-based page number derived from limit and offset.

        Examples
        --------
        >>> Page(limit=10, offset=0).page_number
        1
        >>> Page(limit=10, offset=10).page_number
        2
        >>> Page(limit=10, offset=50).page_number
        6

        """
        return (self.offset // self.limit) + 1


# ── Paginated (response) ──────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Paginated(Generic[T]):
    """Carries one page of results together with the full result-set size.

    Parameters
    ----------
    items:
        The items for this page (length ≤ ``page.limit`` when a
        :class:`Page` is also available).
    total:
        Total number of items across *all* pages.
    page:
        The :class:`Page` descriptor that was used to fetch this
        result.  Optional — can be ``None`` if the caller did not
        pass pagination params.

    Examples
    --------
    >>> Paginated(items=[1, 2, 3], total=42, page=Page(limit=3, offset=0))
    Paginated(items=[1, 2, 3], total=42, page=Page(limit=3, offset=0))

    """

    items: Sequence[T]
    total: int
    page: Page | None = field(default=None)

    def __post_init__(self) -> None:
        """Validate total after initialisation."""
        if self.total < 0:
            raise ValueError(f"Paginated.total must be ≥ 0, got {self.total}")

    # ── Convenience helpers ───────────────────────────────────

    @property
    def count(self) -> int:
        """Number of items in *this* page."""
        # PHASE 0 FIX: removed stale `# type: ignore[arg-type]`
        # — Sequence[T] already supports len().
        return len(self.items)

    @property
    def has_next(self) -> bool:
        """``True`` if there are more pages after this one.

        Computed as: ``(offset + limit) < total``.
        Returns ``False`` when no :class:`Page` was supplied.

        Examples
        --------
        >>> Paginated(items=list(range(10)), total=42,
        ...           page=Page(limit=10, offset=0)).has_next
        True
        >>> Paginated(items=list(range(2)), total=12,
        ...           page=Page(limit=10, offset=10)).has_next
        False

        """
        if self.page is None:
            return False
        return (self.page.offset + self.page.limit) < self.total

    @property
    def has_prev(self) -> bool:
        """``True`` if there are pages before this one.

        Returns ``False`` on the first page or when no :class:`Page`
        was supplied.

        Examples
        --------
        >>> Paginated(items=[], total=42,
        ...           page=Page(limit=10, offset=0)).has_prev
        False
        >>> Paginated(items=[], total=42,
        ...           page=Page(limit=10, offset=10)).has_prev
        True

        """
        if self.page is None:
            return False
        return self.page.offset > 0

    @property
    def total_pages(self) -> int | None:
        """Total number of pages, or ``None`` if no :class:`Page` was supplied.

        Calculated via ``ceil(total / limit)`` so that a partial last
        page is always counted.  Returns ``0`` for an empty result-set.

        Examples
        --------
        >>> Paginated(items=[], total=0,
        ...           page=Page(limit=10, offset=0)).total_pages
        0
        >>> Paginated(items=[], total=42,
        ...           page=Page(limit=10, offset=0)).total_pages
        5
        >>> Paginated(items=[], total=41,
        ...           page=Page(limit=10, offset=0)).total_pages
        5

        """
        if self.page is None:
            return None
        if self.total == 0:
            return 0
        return math.ceil(self.total / self.page.limit)

    @property
    def current_page_number(self) -> int | None:
        """1-based page number, or ``None`` if no :class:`Page` was supplied.

        Delegates to :attr:`Page.page_number`.
        """
        if self.page is None:
            return None
        return self.page.page_number

    def __iter__(self) -> Iterator[T]:
        """Iterate over the items in this page."""
        return iter(self.items)

    def __len__(self) -> int:
        """Return the number of items in this page."""
        return self.count

    def __bool__(self) -> bool:
        """Return ``True`` if this page has at least one item."""
        return self.count > 0
