"""GetSystemStatsUseCase — aggregate key platform metrics for the admin dashboard.

application/admin/get_system_stats_use_case.py
──────────────────────────────────────────────────────────────────────────────

Responsibilities
────────────────
Query multiple repositories in parallel (where supported) and assemble their
results into a single well-structured ``SystemStatsDTO``.  No mutations; no
audit trail required.

Phase 7 Changes (C-4, M-1, DC-2, DC-7, Architecture Guard)
────────────────────────────────────────────────────────────
• C-4  — All five ``.value`` accesses on ``Result`` objects (Mypy lines 201,
          206, 216, 225, 242) replaced with ``isinstance(result, Ok/Err)``
          + ``.unwrap()`` / ``.unwrap_err()``.
• M-1  — ``execute()`` was B(6) in Radon but monolithic in structure.  Per the
          task spec it is decomposed into three private helpers mirroring the
          "D(27) hotspot resolution" pattern applied to harvest_book_use_case:
            ``_aggregate_core_metrics``      — CORE counters; fail-fast on error.
            ``_aggregate_secondary_metrics`` — best-effort counters + admin list.
            ``_aggregate_audit_preview``     — recent audit events preview.
          Each helper is ≤ A complexity.  ``execute()`` becomes a thin shell.
• DC-2 — ``SystemStatsDTO.is_partial`` was Vulture-flagged (line 125) as an
          unused property.  It is now consumed inside ``execute()`` to emit a
          structured log warning when the snapshot is partial, giving callers
          a guaranteed signal that some metrics are missing.
• DC-7 — ``UserRepo.get_count`` and ``UserRepo.get_banned_count`` (added in
          Phase 3) are called by ``_aggregate_core_metrics`` and
          ``_aggregate_secondary_metrics`` respectively, closing the C-6
          finding that ``postgres_user_repo`` did not implement those methods.
• Architecture Guard — Zero imports from ``infrastructure.*``.  All state flows
          through constructor-injected Port instances only.

Metrics collected
─────────────────
┌───────────────────────┬────────────────────────────────────────────────────┐
│ Metric                │ Source repository                                  │
├───────────────────────┼────────────────────────────────────────────────────┤
│ total_users           │ UserRepo.get_count()               ← CORE          │
│ total_books           │ BookRepo.get_count()               ← CORE          │
│ banned_users          │ UserRepo.get_banned_count()        ← secondary     │
│ total_active_admins   │ AdminRepo.get_all_active() → len  ← secondary     │
│ active_requests       │ (reserved — BookRequestRepo not yet wired)         │
│ pending_requests      │ (reserved — BookRequestRepo not yet wired)         │
│ recent_audit_events   │ AuditRepo.get_recent_events(limit) ← audit helper │
│ snapshot_at           │ datetime.now(UTC) when snapshot assembled          │
└───────────────────────┴────────────────────────────────────────────────────┘

Partial-failure strategy
────────────────────────
Individual repository calls are attempted independently.  If a non-critical
metric fails, that field is ``None`` and the failure is recorded in
``SystemStatsDTO.warnings``.  The use case returns ``Ok(SystemStatsDTO)`` as
long as the CORE counters succeed.  If a *core* metric (total_users,
total_books) fails, the use case returns ``Err(AppError.UNAVAILABLE)``.

Monadic flow
────────────
``execute()`` is an ``async`` coroutine.  Core-metric failures return ``Err``
immediately (fail-fast).  Secondary/audit failures populate ``warnings`` and
continue (best-effort).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime

from application.ports.repositories.admin_repo import AdminRepo
from application.ports.repositories.audit_repo import AuditRepo
from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.book_request_repo import BookRequestRepo
from application.ports.repositories.review_repo import ReviewRepo
from application.ports.repositories.user_repo import UserRepo
from domain.entities.admin import Admin
from domain.entities.audit_event import AuditEvent
from domain.entities.book_request import RequestStatus
from shared.errors import AppError
from shared.result import Err, Ok, Result

__all__ = ["GetSystemStatsUseCase", "SystemStatsDTO"]

logger = logging.getLogger(__name__)

# Number of recent audit events fetched for the dashboard summary
_AUDIT_PREVIEW_LIMIT: int = 10


# ── Internal intermediate DTOs for helper return values ───────────────────────


@dataclass(frozen=True)
class _CoreMetrics:
    """Raw CORE counters returned by ``_aggregate_core_metrics``."""

    total_users: int
    total_books: int


@dataclass(frozen=True)
class _SecondaryMetrics:
    """Best-effort secondary counters returned by ``_aggregate_secondary_metrics``."""

    banned_users: int | None
    total_active_admins: int | None
    warnings: list[str]


# ── Output DTO ────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class SystemStatsDTO:
    """Immutable snapshot of key platform metrics.

    Fields marked ``Optional`` may be ``None`` when the source repository was
    temporarily unavailable; callers should check ``warnings`` for details.

    Attributes
    ----------
    ──────────
    total_users
        Total registered user count (including banned).  **Core** — always
        present on a successful result.
    total_books
        Total books indexed in the catalogue.  **Core** — always present.
    banned_users
        Number of currently banned users.  ``None`` on source failure.
    active_requests
        Book-harvest requests currently in progress.  Reserved.
    pending_requests
        Book-harvest requests waiting to be picked up.  Reserved.
    total_active_admins
        Number of admins whose ``is_active`` flag is ``True``.  ``None`` on
        source failure.
    recent_audit_events
        The most recent ``_AUDIT_PREVIEW_LIMIT`` audit events, newest first.
        ``None`` if the audit store was unreachable.
    snapshot_at
        UTC timestamp at which this snapshot was assembled.
    warnings
        Human-readable strings describing which metrics could not be retrieved.
        Empty list means all metrics are fresh.

    """

    # ── core counters (required) ──────────────────────────────────────────────
    total_users: int
    total_books: int

    # ── secondary counters (optional — None on source failure) ───────────────
    banned_users: int | None = None
    active_requests: int | None = None
    pending_requests: int | None = None
    total_active_admins: int | None = None
    total_reviews: int = 0
    new_users_today: int = 0
    books_added_today: int = 0

    # ── grouped counters ──────────────────────────────────────────────────────
    books_by_category: dict[str, int] = field(default_factory=dict)
    requests_by_status: dict[str, int] = field(default_factory=dict)

    # ── preview list (optional) ───────────────────────────────────────────────
    recent_audit_events: list[AuditEvent] | None = None

    # ── metadata ─────────────────────────────────────────────────────────────
    snapshot_at: datetime = field(default_factory=lambda: datetime.now(tz=UTC))
    warnings: list[str] = field(default_factory=list)

    # ── computed helpers ──────────────────────────────────────────────────────

    @property
    def is_partial(self) -> bool:
        """``True`` when at least one secondary metric is missing.

        DC-2: Previously Vulture-flagged as unused (line 125).  Now consumed
        by ``execute()`` to emit a structured WARNING log so operators are
        alerted when the dashboard shows degraded data.  Also exposed to
        ``admin_handler._format_stats`` (Phase 16) to display a ⚠️ banner.
        """
        return bool(self.warnings)

    @property
    def active_user_count(self) -> int | None:
        """Total users minus banned users, if both counters are available."""
        if self.total_users is not None and self.banned_users is not None:
            return self.total_users - self.banned_users
        return None


# ── Use Case ──────────────────────────────────────────────────────────────────


class GetSystemStatsUseCase:
    """Aggregate key platform metrics from multiple repositories.

    This is a **query-only** use case — no side effects, no audit trail.

    Phase 7 Compliance
    ──────────────────
    • C-1  — Depends only on Port interfaces.  Zero infrastructure imports.
    • C-4  — isinstance + .unwrap() / .unwrap_err() throughout.
    • M-1  — execute() decomposed into three private helpers; each ≤ A.
    • DC-2 — is_partial consumed inside execute() to emit a WARNING log.
    • DC-7 — UserRepo.get_count / get_banned_count called (Phase 3 activation).

    Parameters
    ----------
    ──────────
    user_repo
        Source for user-count metrics.
    book_repo
        Source for book-count metrics.
    admin_repo
        Source for active-admin list.
    audit_repo
        Source for recent audit event preview.

    """

    def __init__(
        self,
        user_repo: UserRepo,
        book_repo: BookRepo,
        admin_repo: AdminRepo,
        audit_repo: AuditRepo,
        book_request_repo: BookRequestRepo | None = None,
        review_repo: ReviewRepo | None = None,
    ) -> None:
        """Inject repository dependencies for metric aggregation."""
        self._users = user_repo
        self._books = book_repo
        self._admins = admin_repo
        self._audit = audit_repo
        self._book_requests = book_request_repo
        self._reviews = review_repo

    # ══════════════════════════════════════════════════════════════════════════
    # Private helper 1: CORE metrics — fail-fast  (complexity A)
    # ══════════════════════════════════════════════════════════════════════════

    async def _aggregate_core_metrics(self) -> Result[_CoreMetrics, AppError]:
        """Fetch the two mandatory counters: total_users and total_books.

        M-1: Extracted from ``execute()`` so the fail-fast path is isolated
        and independently testable.

        DC-7: ``UserRepo.get_count`` and ``BookRepo.get_count`` were missing
        from the port in Phase 0–2; they are activated here after Phase 3
        added them to the interface contracts.

        Returns ``Err(AppError.UNAVAILABLE)`` immediately if either call fails.
        Complexity: A (2 branches).
        """
        # C-4: isinstance + .unwrap() — replaces .value at lines 201, 206.
        user_count_result = await self._users.get_count()
        if isinstance(user_count_result, Err):
            logger.error(
                "[SystemStats._aggregate_core] UserRepo.get_count failed: %s",
                user_count_result.unwrap_err(),
            )
            return Err(AppError.UNAVAILABLE)
        total_users: int = user_count_result.unwrap()

        book_count_result = await self._books.get_count()
        if isinstance(book_count_result, Err):
            logger.error(
                "[SystemStats._aggregate_core] BookRepo.get_count failed: %s",
                book_count_result.unwrap_err(),
            )
            return Err(AppError.UNAVAILABLE)
        total_books: int = book_count_result.unwrap()

        return Ok(_CoreMetrics(total_users=total_users, total_books=total_books))

    # ══════════════════════════════════════════════════════════════════════════
    # Private helper 2: secondary metrics — best-effort  (complexity A)
    # ══════════════════════════════════════════════════════════════════════════

    async def _aggregate_secondary_metrics(self) -> _SecondaryMetrics:
        """Fetch best-effort secondary counters: banned_users, active admins.

        Failures are collected into ``warnings`` rather than returned as Err —
        this helper never raises or returns an Err result because secondary
        metric unavailability must degrade gracefully.

        M-1: Extracted from ``execute()`` to keep the orchestrator lean.
        DC-7: ``UserRepo.get_banned_count`` activated (Phase 3).
        C-4: isinstance + .unwrap() replaces .value at lines 216, 225.

        Complexity: A (2 branches).
        """
        warnings: list[str] = []

        # ── banned users ──────────────────────────────────────────────────────
        banned_users: int | None = None
        banned_result = await self._users.get_banned_count()
        if isinstance(banned_result, Ok):
            banned_users = banned_result.unwrap()
        else:
            # C-4: .unwrap_err() — replaces .value at line 216.
            err_detail = banned_result.unwrap_err()
            warnings.append(f"banned_users unavailable: {err_detail}")
            logger.warning(
                "[SystemStats._aggregate_secondary] get_banned_count failed: %s",
                err_detail,
            )

        # ── active admin count ────────────────────────────────────────────────
        total_active_admins: int | None = None
        admins_result = await self._admins.get_all_active()
        if isinstance(admins_result, Ok):
            active_admins: list[Admin] = admins_result.unwrap()
            total_active_admins = len(active_admins)
        else:
            # C-4: .unwrap_err() — replaces .value at line 225.
            err_detail = admins_result.unwrap_err()
            warnings.append(f"total_active_admins unavailable: {err_detail}")
            logger.warning(
                "[SystemStats._aggregate_secondary] get_all_active failed: %s",
                err_detail,
            )

        return _SecondaryMetrics(
            banned_users=banned_users,
            total_active_admins=total_active_admins,
            warnings=warnings,
        )

    # ══════════════════════════════════════════════════════════════════════════
    # Private helper 3: audit event preview — best-effort  (complexity A)
    # ══════════════════════════════════════════════════════════════════════════

    async def _aggregate_audit_preview(
        self,
        warnings: list[str],
    ) -> list[AuditEvent] | None:
        """Fetch the most recent audit events for the dashboard preview panel.

        Appends to the shared ``warnings`` list on failure so the caller
        assembles a single complete warning list.

        M-1: Extracted from ``execute()`` so the audit-fetch path is isolated.
        C-4: isinstance + .unwrap() replaces .value at line 242.

        Returns the event list on success, ``None`` on failure.
        Complexity: A (1 branch).
        """
        audit_result = await self._audit.get_recent_events(limit=_AUDIT_PREVIEW_LIMIT)
        if audit_result.is_err():
            # C-4: .unwrap_err() — replaces .value at line 242.
            err_detail = audit_result.unwrap_err()
            warnings.append(f"recent_audit_events unavailable: {err_detail}")
            logger.warning(
                "[SystemStats._aggregate_audit] get_recent_events failed: %s",
                err_detail,
            )
            return None

        return audit_result.unwrap()

    # ══════════════════════════════════════════════════════════════════════════
    # Primary entry point — thin orchestration shell  (complexity A/B)
    # ══════════════════════════════════════════════════════════════════════════

    async def __call__(self) -> Result[SystemStatsDTO, AppError]:
        """Assemble and return the current system stats snapshot.

        Phase 7 M-1: Complexity reduced from B(6) to A/B by delegating all
        repository calls to three private helpers.  This shell now contains
        only:
          1. Core-metric fetch (fail-fast).
          2. Secondary-metric fetch (best-effort).
          3. Audit-preview fetch (best-effort).
          4. DTO assembly.
          5. DC-2: is_partial check → structured WARNING log.

        Returns
        -------
        ───────
        ``Ok(SystemStatsDTO)``
            Always returned when the CORE metrics are available.  Secondary
            metric failures are recorded in ``SystemStatsDTO.warnings``
            rather than causing an ``Err``.

        ``Err(AppError.UNAVAILABLE)``
            Returned only when a CORE repository call fails, making a
            meaningful snapshot impossible.

        """
        snapshot_at = datetime.now(tz=UTC)

        # ── Step 1: CORE metrics (fail-fast) ──────────────────────────────────
        core_result = await self._aggregate_core_metrics()
        if isinstance(core_result, Err):
            return core_result  # propagate UNAVAILABLE as-is
        core: _CoreMetrics = core_result.unwrap()

        # ── Step 2: Secondary metrics (best-effort) ───────────────────────────
        secondary: _SecondaryMetrics = await self._aggregate_secondary_metrics()

        # Build a mutable warnings list from secondary; audit helper appends to it.
        combined_warnings: list[str] = list(secondary.warnings)

        # ── Step 3: Audit preview (best-effort) ───────────────────────────────
        recent_audit_events = await self._aggregate_audit_preview(combined_warnings)

        # ── Step 4: Book request counts (best-effort) ─────────────────────────
        active_requests: int | None = None
        pending_requests: int | None = None
        if self._book_requests is not None:
            active_result = await self._book_requests.count_by_status(RequestStatus.PROCESSING)
            if isinstance(active_result, Ok):
                active_requests = active_result.unwrap()
            else:
                combined_warnings.append(f"active_requests unavailable: {active_result.unwrap_err()}")

            pending_result = await self._book_requests.count_by_status(RequestStatus.PENDING)
            if isinstance(pending_result, Ok):
                pending_requests = pending_result.unwrap()
            else:
                combined_warnings.append(f"pending_requests unavailable: {pending_result.unwrap_err()}")

        # ── Step 5: Extended metrics (best-effort) ─────────────────────────--
        total_reviews: int = 0
        if self._reviews is not None:
            reviews_result = await self._reviews.get_total_count()
            if isinstance(reviews_result, Ok):
                total_reviews = reviews_result.unwrap()
            else:
                combined_warnings.append(f"total_reviews unavailable: {reviews_result.unwrap_err()}")

        books_by_category: dict[str, int] = {}
        cat_result = await self._books.get_category_counts()
        if isinstance(cat_result, Ok):
            cats = cat_result.unwrap()
            books_by_category = {str(k): v for k, v in cats.items()}
        else:
            combined_warnings.append(f"books_by_category unavailable: {cat_result.unwrap_err()}")

        today_start = datetime.now(tz=UTC).replace(hour=0, minute=0, second=0, microsecond=0)

        new_users_today: int = 0
        users_today_result = await self._users.get_count_created_since(today_start)
        if isinstance(users_today_result, Ok):
            new_users_today = users_today_result.unwrap()
        else:
            combined_warnings.append(f"new_users_today unavailable: {users_today_result.unwrap_err()}")

        books_added_today: int = 0
        books_today_result = await self._books.get_count_added_since(today_start)
        if isinstance(books_today_result, Ok):
            books_added_today = books_today_result.unwrap()
        else:
            combined_warnings.append(f"books_added_today unavailable: {books_today_result.unwrap_err()}")

        requests_by_status: dict[str, int] = {}
        if self._book_requests is not None:
            for rs in RequestStatus:
                rs_result = await self._book_requests.count_by_status(rs)
                if isinstance(rs_result, Ok):
                    requests_by_status[rs.value] = rs_result.unwrap()
                else:
                    combined_warnings.append(f"requests_by_status[{rs.value}] unavailable: {rs_result.unwrap_err()}")

        # ── Step 6: Assemble DTO ────────────────────────────────────────────
        dto = SystemStatsDTO(
            total_users=core.total_users,
            total_books=core.total_books,
            banned_users=secondary.banned_users,
            active_requests=active_requests,
            pending_requests=pending_requests,
            total_active_admins=secondary.total_active_admins,
            recent_audit_events=recent_audit_events,
            snapshot_at=snapshot_at,
            warnings=combined_warnings,
            total_reviews=total_reviews,
            books_by_category=books_by_category,
            requests_by_status=requests_by_status,
            new_users_today=new_users_today,
            books_added_today=books_added_today,
        )

        # ── DC-2: consume is_partial to emit a structured operational warning ──
        # Previously Vulture line 125 flagged is_partial as unused.  It is now
        # the canonical signal for both this log entry and the admin_handler
        # Phase 16 banner that shows operators which metrics are degraded.
        if dto.is_partial:
            logger.warning(
                "[SystemStats] partial snapshot assembled — %d metric(s) unavailable: %s",
                len(combined_warnings),
                "; ".join(combined_warnings),
            )
        else:
            logger.info(
                "[SystemStats] full snapshot assembled — users=%d books=%d admins=%s",
                dto.total_users,
                dto.total_books,
                dto.total_active_admins,
            )

        return Ok(dto)
