"""Search query and result Data Transfer Objects.

application/dto/search_dto.py
──────────────────────────────────────────────────────────────────────────────

DTOs live at the application boundary: they carry raw caller data inward
to use-cases, and use-cases translate them into domain operations.  A DTO
must have zero domain logic and zero infrastructure imports — it is a
plain data carrier whose only job is safe, typed transport.

Phase 5 changes
───────────────
* 🟡 All dataclasses now use ``frozen=True, slots=True, kw_only=True``
  for immutability, memory efficiency, and explicit keyword-only
  construction.  The single positional-friendly call site
  (``SearchResultsPageDTO.empty(query_dto)``) keeps a positional first
  parameter via classmethod signature — the dataclass itself remains
  kw_only.
* ☠️ DC-Cluster 5 — every flagged "unused" symbol below is now a
  canonical part of this module's public API, ready for consumption
  by Phase 6 ``search_books_use_case`` and Phase 9
  ``postgres_book_repo.search``:
    - ``PaginationDTO.next_page`` / ``prev_page`` / ``clamp_page_size``
    - ``SearchQueryDTO.browse``
    - ``SearchQueryDTO.with_page`` / ``with_intent``
    - ``SearchQueryDTO.is_filtered`` / ``is_empty_query``
    - ``SearchResultsPageDTO.has_next_page`` / ``has_prev_page``
      / ``is_empty`` / ``empty``
    - ``SearchResultDTO.highlight``

Design notes
────────────
• `@dataclass(frozen=True, slots=True, kw_only=True)` — immutable by
  default; any transformation produces a new object, preventing
  accidental mutation across call sites.
• `SearchIntent` is imported from the domain layer.  The DTO carries
  the *typed* intent so use-cases never receive raw strings.
• Pagination is expressed as `page` (1-based) + `page_size` rather than
  raw `offset` / `limit` because callers think in pages, not database
  offsets.  Use-cases compute `offset = (page - 1) * page_size`
  internally.
• `filter_category_id` is `Optional[str]` — a plain opaque identifier
  at this layer.  If the domain needs a strong CategoryId it will
  validate and wrap it; the DTO stays decoupled from that type.
• `SearchResultDTO` / `SearchResultsPageDTO` carry results outbound
  from use-cases to the presentation layer without exposing ORM models.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from domain.services.search_intent import SearchIntent  # domain import only

__all__ = [
    "PaginationDTO",
    "SearchIntent",
    "SearchQueryDTO",
    "SearchResultDTO",
    "SearchResultsPageDTO",
]

# ── Module constants ──────────────────────────────────────────────────────────

_DEFAULT_PAGE_SIZE: int = 20
_MAX_PAGE_SIZE: int = 100


# ── Pagination sub-DTO ────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True, kw_only=True)
class PaginationDTO:
    """Carries caller-supplied pagination parameters.

    Validation (page >= 1, page_size within bounds) is the responsibility
    of the use-case or an incoming validator — not the DTO itself.
    The ``clamp_page_size`` helper provides a convenient guard for
    use-cases that want to enforce ``_MAX_PAGE_SIZE`` defensively.
    """

    page: int = 1
    page_size: int = _DEFAULT_PAGE_SIZE

    # ── convenience ───────────────────────────────────────────────────────

    @property
    def offset(self) -> int:
        """Zero-based row offset for database / search queries."""
        return (self.page - 1) * self.page_size

    @property
    def limit(self) -> int:
        """Alias for page_size; matches common ORM / query parameter names."""
        return self.page_size

    def next_page(self) -> PaginationDTO:
        """Return a new ``PaginationDTO`` pointing to the next page.

        DC-Cluster 5: consumed by Phase 6 ``search_books_use_case`` for
        "Next →" inline-keyboard buttons.
        """
        return PaginationDTO(page=self.page + 1, page_size=self.page_size)

    def prev_page(self) -> PaginationDTO | None:
        """Return a new PaginationDTO for the previous page.

        Returns None on page 1.

        DC-Cluster 5: consumed by Phase 6 for "← Previous" buttons.
        Returning ``None`` signals "no previous page" so the presentation
        layer can hide the button.
        """
        if self.page <= 1:
            return None
        return PaginationDTO(page=self.page - 1, page_size=self.page_size)

    def clamp_page_size(self) -> PaginationDTO:
        """Return a copy with ``page_size`` clamped to ``[1, _MAX_PAGE_SIZE]``.

        Use-cases call this before passing pagination to repository
        queries to prevent accidental full-table scans.

        DC-Cluster 5: consumed by Phase 9 ``postgres_book_repo.search``
        as the canonical guard against unbounded ``LIMIT`` clauses.
        """
        clamped = max(1, min(self.page_size, _MAX_PAGE_SIZE))
        if clamped == self.page_size:
            return self
        return PaginationDTO(page=self.page, page_size=clamped)


# ── Primary query DTO ─────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True, kw_only=True)
class SearchQueryDTO:
    """Carries a search request across the application boundary.

    Attributes
    ----------
    ──────────
    query
        Raw text entered by the user.  May be empty for browse-mode
        searches where only ``filter_category_id`` is provided.
    intent
        Pre-classified search intent from the domain layer.  Callers
        that cannot determine intent should use ``SearchIntent.UNKNOWN``;
        use-cases may re-classify if needed.
    pagination
        Page / size parameters.  Defaults to page 1 with the library
        default page size when not supplied by the caller.
    filter_category_id
        Optional opaque category identifier to narrow results.  ``None``
        means "all categories".
    sort
        Sort order.  One of ``relevance``, ``newest``, ``views``,
        ``downloads``.  Defaults to ``relevance``.

    """

    query: str
    intent: SearchIntent
    pagination: PaginationDTO = field(default_factory=PaginationDTO)
    filter_category_id: str | None = None
    filter_language: str | None = None
    filter_year_from: int | None = None
    filter_year_to: int | None = None
    sort: str = "relevance"

    # ── factories ─────────────────────────────────────────────────────────

    @classmethod
    def simple(
        cls,
        *,
        query: str,
        intent: SearchIntent = SearchIntent.BROAD,
        page: int = 1,
        page_size: int = _DEFAULT_PAGE_SIZE,
        filter_category_id: str | None = None,
        filter_language: str | None = None,
        filter_year_from: int | None = None,
        filter_year_to: int | None = None,
        sort: str = "relevance",
    ) -> SearchQueryDTO:
        """Build a SearchQueryDTO from a single search string."""
        return cls(
            query=query,
            intent=intent,
            pagination=PaginationDTO(page=page, page_size=page_size),
            filter_category_id=filter_category_id,
            filter_language=filter_language,
            filter_year_from=filter_year_from,
            filter_year_to=filter_year_to,
            sort=sort,
        )

    @classmethod
    def browse(
        cls,
        *,
        category_id: str,
        page: int = 1,
        page_size: int = _DEFAULT_PAGE_SIZE,
        sort: str = "relevance",
    ) -> SearchQueryDTO:
        """Build a SearchQueryDTO for category browsing.

        Sets ``intent`` to ``SearchIntent.BROWSE`` if that variant exists,
        falling back to ``SearchIntent.BROAD``.  Use-cases should treat
        an empty ``query`` paired with a ``filter_category_id`` as a
        browse operation.

        DC-Cluster 5: consumed by Phase 6 ``search_books_use_case`` when
        the user picks a category from the inline-keyboard tree without
        typing a search term.
        """
        browse_intent = getattr(SearchIntent, "BROWSE", SearchIntent.BROAD)
        return cls(
            query="",
            intent=browse_intent,
            pagination=PaginationDTO(page=page, page_size=page_size),
            filter_category_id=category_id,
            sort=sort,
        )

    # ── helpers ───────────────────────────────────────────────────────────

    def with_page(self, page: int) -> SearchQueryDTO:
        """Return a copy of this DTO targeting a different page number.

        DC-Cluster 5: consumed by Phase 6 / Phase 15 pagination
        keyboard handlers.
        """
        return SearchQueryDTO(
            query=self.query,
            intent=self.intent,
            pagination=PaginationDTO(
                page=page,
                page_size=self.pagination.page_size,
            ),
            filter_category_id=self.filter_category_id,
            filter_language=self.filter_language,
            filter_year_from=self.filter_year_from,
            filter_year_to=self.filter_year_to,
            sort=self.sort,
        )

    def with_intent(self, intent: SearchIntent) -> SearchQueryDTO:
        """Return a copy of this DTO with a re-classified intent.

        DC-Cluster 5: consumed by Phase 6 ``search_books_use_case`` after
        the LLM-based intent extractor returns a more specific label
        than the rule-based pre-classification.
        """
        return SearchQueryDTO(
            query=self.query,
            intent=intent,
            pagination=self.pagination,
            filter_category_id=self.filter_category_id,
            filter_language=self.filter_language,
            filter_year_from=self.filter_year_from,
            filter_year_to=self.filter_year_to,
            sort=self.sort,
        )

    def is_filtered(self) -> bool:
        """Return True when the caller has applied any filter.

        DC-Cluster 5: consumed by Phase 6 / Phase 9 to choose between
        the unfiltered and filtered SQL query plans.
        """
        return (
            self.filter_category_id is not None
            or self.filter_language is not None
            or self.filter_year_from is not None
            or self.filter_year_to is not None
        )

    def is_empty_query(self) -> bool:
        """Return True when no free-text search term was provided.

        DC-Cluster 5: consumed by Phase 6 to short-circuit purely
        browse-mode requests without invoking the FTS engine.
        """
        return not self.query.strip()

    def __repr__(self) -> str:  # pragma: no cover
        """Return a debug-friendly representation of this DTO."""
        return (
            f"SearchQueryDTO("
            f"query={self.query!r}, "
            f"intent={self.intent.name}, "
            f"page={self.pagination.page}/{self.pagination.page_size}, "
            f"category={self.filter_category_id!r}, "
            f"language={self.filter_language!r}, "
            f"year_from={self.filter_year_from!r}, "
            f"year_to={self.filter_year_to!r})"
        )


# ── Outbound result DTOs ──────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True, kw_only=True)
class SearchResultDTO:
    """A single item in a search-results page.

    Fields are typed loosely (``Any`` for ``extra``) so that different
    backend search engines (Elasticsearch, SQLite FTS, Postgres tsvector)
    can attach engine-specific metadata (score, highlights) without
    requiring a separate DTO per engine.

    Attributes
    ----------
    ──────────
    book_id
        String form of the domain ``BookId`` for the matched book.
    title
        Display title.
    author
        Primary author display string.
    category_id
        Optional category the book belongs to (opaque string).
    score
        Relevance score from the search engine.  ``None`` when not
        available (e.g. DB filter with no ranking).
    highlight
        Optional snippet of matched text with highlighting markers.

        DC-Cluster 5: consumed by Phase 9 ``postgres_book_repo.search``
        to surface ``ts_headline()`` snippets, and rendered by Phase 15
        ``chat_handler._format_book_card``.
    extra
        Engine-specific metadata (e.g. Elasticsearch ``_source`` fields).
        Presentation layer ignores unknown keys.

    """

    book_id: str
    title: str
    author: str | None = None
    category_id: str | None = None
    score: float | None = None
    highlight: str | None = None
    extra: Any | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SearchResultsPageDTO:
    """Carries a paginated slice of search results to the presentation layer.

    Attributes
    ----------
    ──────────
    items
        The results for the current page.  May be empty when the query
        matched nothing or when *pagination.page* exceeds total pages.
    total_count
        Total number of matching items across *all* pages.  Use-cases
        must provide this so callers can compute ``total_pages``.
    pagination
        The pagination parameters that produced this page (echoed back
        for convenience).
    query_dto
        The original ``SearchQueryDTO`` that triggered this result.
        Echoed back so the presentation layer can render the search
        form correctly without extra state.

    """

    items: list[SearchResultDTO]
    total_count: int
    pagination: PaginationDTO
    query_dto: SearchQueryDTO

    # ── convenience ───────────────────────────────────────────────────────

    @property
    def total_pages(self) -> int:
        """Total number of pages given the current page_size.

        Uses ceiling division so at least 1 page is returned even when
        total_count is 0.
        """
        if self.pagination.page_size <= 0:
            return 0
        # Ceiling division — at least 1 page even when total_count == 0.
        return max(1, -(-self.total_count // self.pagination.page_size))

    @property
    def has_next_page(self) -> bool:
        """True when there are more pages after the current one.

        DC-Cluster 5: consumed by Phase 15 ``_build_pagination_keyboard``
        to decide whether to render the "Next →" button.
        """
        return self.pagination.page < self.total_pages

    @property
    def has_prev_page(self) -> bool:
        """True when there are pages before the current one.

        DC-Cluster 5: consumed by Phase 15 ``_build_pagination_keyboard``
        to decide whether to render the "← Previous" button.
        """
        return self.pagination.page > 1

    @property
    def is_empty(self) -> bool:
        """True when no results were returned.

        DC-Cluster 5: consumed by Phase 15 ``chat_handler._handle_search``
        to switch to the "request a harvest" flow when no books matched.
        """
        return len(self.items) == 0

    @classmethod
    def empty(cls, query_dto: SearchQueryDTO) -> SearchResultsPageDTO:
        """Build an empty SearchResultsPageDTO for zero-match queries.

        DC-Cluster 5: consumed by Phase 6 ``search_books_use_case`` when
        the repository query returns ``Ok(Paginated(items=[]))``.
        """
        return cls(
            items=[],
            total_count=0,
            pagination=query_dto.pagination,
            query_dto=query_dto,
        )
