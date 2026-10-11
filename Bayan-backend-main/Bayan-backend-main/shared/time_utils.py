"""Timezone-aware UTC helpers and a ClockPort protocol.

Why a ClockPort?
  Calling ``datetime.now()`` directly in domain or application
  code makes time un-controllable in tests.  By depending on
  ``ClockPort`` instead, tests can inject a ``FakeClock`` that
  returns a fixed or advancing timestamp.

Zero external dependencies — stdlib only.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Protocol, runtime_checkable

UtcDatetime = datetime

__all__ = [
    "UTC",
    "ClockPort",
    "FakeClock",
    "SystemClock",
    "UtcDatetime",
    "ensure_utc",
    "utc_from_isoformat",
    "utc_from_timestamp",
    "utc_now",
]

# ── Sentinel timezone constant ────────────────────────────────


# ── Core helpers ──────────────────────────────────────────────


def utc_now() -> datetime:
    """Return the current UTC time as a timezone-aware :class:`datetime`.

    Unlike ``datetime.utcnow()``, the returned object carries
    ``tzinfo=UTC`` so that naive/aware comparisons raise immediately
    rather than silently producing wrong results.

    Returns
    -------
    datetime
        Current moment in UTC with ``tzinfo=timezone.utc``.

    """
    return datetime.now(tz=UTC)


def utc_from_timestamp(ts: float) -> datetime:
    """Convert a POSIX timestamp (seconds since epoch) to a UTC-aware datetime.

    Parameters
    ----------
    ts:
        POSIX timestamp, e.g. ``time.time()`` or a value stored in
        the database.

    Returns
    -------
    datetime
        Equivalent UTC moment with ``tzinfo=timezone.utc``.

    Raises
    ------
    ValueError
        If *ts* is negative (pre-epoch timestamps are rejected to
        prevent accidental sign-flip bugs).

    """
    if ts < 0:
        raise ValueError(f"POSIX timestamp must be ≥ 0, got {ts}")
    return datetime.fromtimestamp(ts, tz=UTC)


def utc_from_isoformat(value: str) -> datetime:
    """Parse an ISO 8601 string and ensure the result is UTC-aware.

    Accepts strings with or without a trailing ``Z`` / ``+00:00``
    offset.  Naive strings (no tzinfo) are assumed to be UTC.

    Parameters
    ----------
    value:
        ISO 8601 datetime string, e.g.
        ``"2024-06-01T12:00:00Z"`` or ``"2024-06-01T12:00:00"``.

    Returns
    -------
    datetime
        UTC-aware datetime.

    Raises
    ------
    ValueError
        If *value* cannot be parsed or carries a non-UTC offset.

    """
    # Python 3.11+ accepts "Z" natively; 3.10 does not.
    normalised = value.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(normalised)
    except ValueError as exc:
        raise ValueError(f"Cannot parse ISO 8601 datetime: {value!r}") from exc

    if dt.tzinfo is None:
        # Treat naive datetimes as UTC (common in SQLite storage).
        return dt.replace(tzinfo=UTC)

    # Convert any offset-aware datetime to pure UTC.
    return dt.astimezone(UTC)


def to_naive_utc(dt: datetime) -> datetime:
    """Strip timezone info from *dt*, assuming it represents UTC.

    DB columns defined as ``TIMESTAMP WITHOUT TIME ZONE`` cannot store
    timezone-aware datetimes via asyncpg.  Call this in adapter/repository
    code before writing datetime values so the driver receives naive
    (but semantically UTC) values.

    Parameters
    ----------
    dt:
        A timezone-aware datetime (preferably UTC) or naive datetime.

    Returns
    -------
    datetime
        A naive datetime equivalent to *dt* in UTC.

    Raises
    ------
    TypeError
        If *dt* is not a :class:`datetime`.
    """
    if not isinstance(dt, datetime):
        raise TypeError(f"to_naive_utc() expects a datetime, got {type(dt).__name__!r}")
    aware = ensure_utc(dt)
    return aware.replace(tzinfo=None)


def ensure_utc(dt: datetime) -> datetime:
    """Normalise *dt* to a timezone-aware UTC :class:`datetime`.

    PHASE 0 — single source of truth replacing four duplicate
    ``_ensure_utc`` clones across the Postgres adapters.

    Behaviour
    ─────────
    • Naive (``dt.tzinfo is None``)  → treated as UTC; ``tzinfo`` is attached.
      This matches asyncpg's default behaviour for legacy ``TIMESTAMP``
      columns where the server stores naive UTC values.
    • Aware in non-UTC tz             → converted to UTC via ``astimezone``.
    • Aware in UTC                    → returned unchanged.

    Parameters
    ----------
    ──────────
    dt:
        Any :class:`datetime` instance — naive or timezone-aware.

    Returns
    -------
    ───────
    datetime
        A UTC-aware datetime equivalent to *dt*.

    Raises
    ------
    ──────
    TypeError
        If *dt* is not a :class:`datetime`.

    """
    if not isinstance(dt, datetime):
        raise TypeError(f"ensure_utc() expects a datetime, got {type(dt).__name__!r}")
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    if dt.tzinfo is UTC:
        return dt
    return dt.astimezone(UTC)


# ── ClockPort protocol ────────────────────────────────────────


@runtime_checkable
class ClockPort(Protocol):
    """Minimal protocol for injectable time sources.

    Any object that implements ``now() -> datetime`` satisfies this
    protocol.  Use it as a dependency in application-layer services::

        class BookService:
            def __init__(self, clock: ClockPort) -> None:
                self._clock = clock

            def create_book(self, ...) -> Book:
                created_at = self._clock.now()
                ...

    In production wire :class:`SystemClock`; in tests wire
    :class:`FakeClock`.
    """

    def now(self) -> datetime:
        """Return the current UTC time as a timezone-aware datetime."""
        ...


# ── Concrete implementations ──────────────────────────────────


class SystemClock:
    """Production :class:`ClockPort` implementation.

    Delegates to :func:`utc_now` so the behaviour is identical to
    calling it directly, but allows the clock to be swapped in tests.
    """

    def now(self) -> datetime:
        """Return :func:`utc_now()`."""
        return utc_now()

    def __repr__(self) -> str:
        """Return a string representation."""
        return "SystemClock()"


class FakeClock:
    """Deterministic :class:`ClockPort` for use in unit tests.

    Parameters
    ----------
    fixed:
        A fixed UTC datetime to return on every call to :meth:`now`.
        If ``None``, defaults to ``2024-01-01T00:00:00+00:00``.

    Examples
    --------
    >>> clock = FakeClock(fixed=datetime(2024, 6, 1, tzinfo=UTC))
    >>> clock.now()
    datetime.datetime(2024, 6, 1, 0, 0, tzinfo=datetime.timezone.utc)

    >>> clock.advance(seconds=30)
    >>> clock.now()
    datetime.datetime(2024, 6, 1, 0, 0, 30, tzinfo=datetime.timezone.utc)

    """

    _DEFAULT_FIXED = datetime(2024, 1, 1, 0, 0, 0, tzinfo=UTC)

    def __init__(self, fixed: datetime | None = None) -> None:
        """Initialise with an optional *fixed* UTC datetime."""
        if fixed is not None and fixed.tzinfo is None:
            raise ValueError(
                "FakeClock requires a timezone-aware datetime; use FakeClock(fixed=datetime(..., tzinfo=UTC))."
            )
        self._current: datetime = fixed if fixed is not None else self._DEFAULT_FIXED

    def now(self) -> datetime:
        """Return the currently configured fixed time."""
        return self._current

    def advance(
        self,
        *,
        days: int = 0,
        hours: int = 0,
        minutes: int = 0,
        seconds: int = 0,
        microseconds: int = 0,
    ) -> None:
        """Move the clock forward by the specified duration.

        All parameters default to zero; only the ones you supply
        are applied.
        """
        self._current += timedelta(
            days=days,
            hours=hours,
            minutes=minutes,
            seconds=seconds,
            microseconds=microseconds,
        )

    def set(self, dt: datetime) -> None:
        """Jump the clock to an arbitrary point in time.

        Parameters
        ----------
        dt:
            The new fixed time.  Must be timezone-aware.

        """
        if dt.tzinfo is None:
            raise ValueError("FakeClock.set() requires a timezone-aware datetime.")
        self._current = dt

    def __repr__(self) -> str:
        """Return a string representation with the current fixed time."""
        return f"FakeClock(fixed={self._current.isoformat()!r})"
