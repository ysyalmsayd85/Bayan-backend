"""Outbound Port — External Book Discovery Service.

application/ports/external/discovery_port.py
──────────────────────────────────────────────────────────────────────────────

PURPOSE
───────
Abstracts "subject-based catalogue scanning" — the activity of asking
an external authoritative bibliographic source for the latest books
in a given subject area.  This port powers the daily-discovery
worker that proactively adds phantom-book records to the harvest
queue, ensuring the user-facing search always has a deep catalogue
without waiting for someone to ask for each book first.

CURRENT IMPLEMENTATIONS
───────────────────────
``infrastructure.adapters.openlibrary_discovery_adapter.OpenLibraryDiscoveryAdapter``
    Production adapter wrapping ``openlibrary.org``'s
    ``/subjects/<subject>.json`` endpoint.

FUTURE IMPLEMENTATIONS (out of scope for Phase 21)
──────────────────────────────────────────────────
* ``GoogleBooksDiscoveryAdapter``       — "new releases by subject".
* ``SemanticScholarDiscoveryAdapter``   — academic literature mining.
* ``WorldCatDiscoveryAdapter``          — library-of-libraries catalogue.

DESIGN DECISIONS
────────────────
* **Scoring, filtering, and blacklisting are the ADAPTER's
  responsibility.**  The port only returns books that passed the
  adapter's quality bar; the use case enqueues every returned
  candidate verbatim.  This keeps the use case agnostic to
  source-specific quirks.

* **Pagination is offset-based** — the port exposes ``(limit, offset)``
  and the use case is responsible for persisting offsets in cache /
  storage between runs.  Cursor-based pagination is left to a future
  port revision when a source requires it.

* **``min_score`` is a port-level parameter** so different use cases
  can demand different quality bars from the same source without
  duplicating the scoring logic.

* **Books are returned in (score DESC) order.**  Adapters MUST sort
  before returning so the use case can simply iterate.

CLEAN ARCHITECTURE NOTES
────────────────────────
* No domain entity imports — the port surfaces a flat DTO
  (:class:`DiscoveredBook`) to keep the contract independent of any
  Domain shape.  The use case maps this DTO to ``Book`` /
  ``DailyQueueItem`` aggregates at its discretion.
* ``@runtime_checkable`` — supports ``isinstance(adapter, DiscoveryPort)``
  in DI wiring without importing concrete types.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from shared.errors import AppError
from shared.result import Result

__all__ = ["DiscoveredBook", "DiscoveryPort"]


# ══════════════════════════════════════════════════════════════════════════════
# DTO
# ══════════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True, slots=True)
class DiscoveredBook:
    """One scored candidate book returned by a :class:`DiscoveryPort`.

    Fields are intentionally minimal — only what the daily-discovery
    use case needs to construct a phantom :class:`Book` and enqueue a
    :class:`DailyQueueItem`.  Sources that expose richer metadata
    (description, ISBN, etc.) should layer it in via a subclass or a
    parallel "details" port.

    Fields
    ──────
    title:
        Canonical title.  Non-empty.
    author:
        First listed author, or ``"غير معروف"`` when the source has
        no attribution.
    work_key:
        Source-native work identifier (e.g. ``"/works/OL12345W"``
        from OpenLibrary).  Optional — adapters may set ``None``.
    pub_year:
        Earliest publication year, or ``None`` when unknown.
    score:
        Numeric quality score on the source's own scale (typically
        0.0–10.0).  Higher = better.
    languages:
        ISO 639-3 codes (e.g. ``("ara", "eng")``).  Best-effort —
        empty tuple is valid.
    subject:
        The subject slug used to query the source (``"physics"``,
        ``"fiction"``, …).  Echoed back verbatim for traceability.
    category_id:
        The local category id corresponding to *subject*.  Mapped by
        the caller via its own subject→category lookup.
    """

    title: str
    author: str
    work_key: str | None
    pub_year: int | None
    score: float
    languages: tuple[str, ...]
    subject: str
    category_id: int


# ══════════════════════════════════════════════════════════════════════════════
# Port
# ══════════════════════════════════════════════════════════════════════════════


@runtime_checkable
class DiscoveryPort(Protocol):
    """Outbound port for external book-catalogue discovery.

    Adapters implementing this Protocol must:
      * Apply source-specific scoring and quality filtering.
      * Return at most ``limit`` books, sorted by descending score.
      * Translate transport-layer exceptions into ``Result[…, AppError]``
        — no exceptions cross the port boundary.
    """

    async def discover_subject(
        self,
        *,
        subject: str,
        category_id: int,
        limit: int = 50,
        offset: int = 0,
        min_score: float = 4.0,
    ) -> Result[list[DiscoveredBook], AppError]:
        """Fetch up to *limit* books for *subject*, score-filtered.

        Parameters
        ----------
        ──────────
        subject:
            Source-specific subject slug.  For OpenLibrary this is the
            URL fragment after ``/subjects/`` — e.g. ``"physics"``,
            ``"fiction"``, ``"programming"``.
        category_id:
            Local category id this subject maps to.  Returned books
            carry this value verbatim; the use case stores it on the
            phantom :class:`Book`.
        limit:
            Maximum number of books to return.  Sources may have their
            own caps; adapters MUST respect them and not exceed *limit*.
        offset:
            Pagination offset.  The use case is responsible for
            tracking this between calls (e.g. via cache).
        min_score:
            Quality threshold.  Adapters MUST filter out books scoring
            below this value *before* returning.  Defaults to ``4.0``
            (matches the legacy ``run_daily_discovery`` setting).

        Returns
        -------
        ───────
        ``Ok(list[DiscoveredBook])``
            Filtered, score-sorted (descending) candidates.  Empty
            list when the offset is past the end of the catalogue or
            no books cleared the quality bar.
        ``Err(AppError)``
            - ``AppError.RATE_LIMITED``     — server returned 429.
            - ``AppError.UNAVAILABLE``      — network failure or 5xx.
            - ``AppError.PARSE_ERROR``      — malformed response payload.
            - ``AppError.INVALID_ARGUMENT`` — *subject* empty,
              *limit* ≤ 0, or *offset* < 0.

        """
        ...
