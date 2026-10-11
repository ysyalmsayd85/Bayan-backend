"""Railway-oriented Result[T, E] monad.

Design goals:
  - Zero external dependencies (stdlib only).
  - Fully typed — passes strict mypy / pyright in --strict mode.
  - Exhaustive pattern-matching support via __match_args__.
  - True Generic Base Class inheritance (No Union hacks).

PHASE 0 FIX (Critical C-4 root cause):
  Both ``Ok.__eq__`` and ``Err.__eq__`` previously returned the result of
  ``self._value == other._value`` directly.  Because ``T`` and ``E`` are
  ``TypeVar``s with no upper bound, mypy infers the comparison as
  returning ``Any``, which violates ``--strict`` mode's
  ``[no-any-return]``.  An old ``# type: ignore[comparison-overlap]`` was
  no longer needed (mypy `[unused-ignore]`).  Both issues are fixed by
  wrapping the comparison in ``bool(...)`` and removing the stale ignore.

PHASE 3 AUDIT FIX (M-14):
  ``bool(self._value == other._value)`` can still RAISE if the two wrapped
  values are of mutually incomparable types whose ``__eq__`` raises
  ``TypeError`` instead of returning ``NotImplemented`` (some custom types
  do this).  Equality must never raise.  Both ``__eq__`` methods now wrap
  the comparison in try/except TypeError and treat incomparable values as
  "not equal" (return False), logging at DEBUG for observability.

PHASE 0 ACTIVATION (DC-Cluster 3):
  Every method on ``Result``, ``Ok`` and ``Err`` is the canonical
  access surface.  Subsequent phases REPLACE every ``result.value`` site
  with one of these methods (or pattern-matching on ``Ok``/``Err``).
  Vulture will stop flagging them once those phases land.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from typing import (
    Any,
    Final,
    Generic,
    NoReturn,
    TypeVar,
    final,
)

__all__ = ["Err", "Ok", "Result", "UnwrapError"]

logger = logging.getLogger(__name__)

T = TypeVar("T")  # success value type
E = TypeVar("E")  # error value type
T2 = TypeVar("T2")  # mapped success type
E2 = TypeVar("E2")  # mapped error type
U = TypeVar("U")  # generic fold output type


class UnwrapError(RuntimeError):
    """Raised when :meth:`Ok.unwrap_err` or :meth:`Err.unwrap` is called."""

    def __init__(self, message: str, value: object) -> None:
        """Wrap *value* in a descriptive RuntimeError."""
        super().__init__(message)
        self.value: Final = value


# ── Base Result Class ─────────────────────────────────────────


class Result(Generic[T, E]):
    """Base generic class for the Result monad.

    Usage::

        def fetch_user(id: int) -> Result[User, str]: ...

    Canonical access patterns (use these — never reach for ``.value``)::

        match result:
            case Ok(value):
                ...
            case Err(error):
                ...

        # OR
        if isinstance(result, Ok):
            handle_success(result.value)
        else:
            handle_failure(result.error)

        # OR functional style
        return result.map(transform).unwrap_or(default)
    """

    __slots__ = ()

    @property
    def error(self) -> E:
        """Return the wrapped error value or raise :class:`UnwrapError`.

        Shorthand for :meth:`unwrap_err`.
        """
        raise NotImplementedError

    def is_ok(self) -> bool:
        """Return ``True`` if this is an :class:`Ok` value."""
        raise NotImplementedError

    def is_err(self) -> bool:
        """Return ``True`` if this is an :class:`Err` value."""
        raise NotImplementedError

    def unwrap(self) -> T:
        """Return the wrapped value or raise :class:`UnwrapError`."""
        raise NotImplementedError

    def unwrap_or(self, default: T) -> T:
        """Return the wrapped value or *default* on :class:`Err`."""
        raise NotImplementedError

    def unwrap_or_else(self, f: Callable[[E], T]) -> T:
        """Return the wrapped value or compute one via *f* on :class:`Err`."""
        raise NotImplementedError

    def unwrap_err(self) -> E:
        """Return the wrapped error or raise :class:`UnwrapError`."""
        raise NotImplementedError

    def expect(self, msg: str) -> T:
        """Return the wrapped value or raise :class:`UnwrapError` with *msg*."""
        raise NotImplementedError

    def expect_err(self, msg: str) -> E:
        """Return the wrapped error or raise :class:`UnwrapError` with *msg*."""
        raise NotImplementedError

    def map(self, f: Callable[[T], T2]) -> Result[T2, E]:
        """Apply *f* to the wrapped value or pass through :class:`Err`."""
        raise NotImplementedError

    def map_err(self, f: Callable[[E], E2]) -> Result[T, E2]:
        """Apply *f* to the wrapped error or pass through :class:`Ok`."""
        raise NotImplementedError

    def and_then(self, f: Callable[[T], Result[T2, E]]) -> Result[T2, E]:
        """Chain a fallible computation on :class:`Ok`."""
        raise NotImplementedError

    def or_else(self, f: Callable[[E], Result[T, E2]]) -> Result[T, E2]:
        """Chain a recovery computation on :class:`Err`."""
        raise NotImplementedError

    def fold(self, on_ok: Callable[[T], U], on_err: Callable[[E], U]) -> U:
        """Reduce either variant to a single value."""
        raise NotImplementedError

    def __iter__(self) -> Iterator[T]:
        """Yield the wrapped value or raise."""
        raise NotImplementedError

    def __bool__(self) -> bool:
        """Return ``True`` for :class:`Ok`, ``False`` for :class:`Err`."""
        raise NotImplementedError

    # ── Factory Helpers (Backward Compatibility) ─────────────
    @staticmethod
    def ok(value: T2) -> Result[T2, Any]:
        """Wrap *value* in an :class:`Ok`."""
        return Ok(value)

    @staticmethod
    def err(error: E2) -> Result[Any, E2]:
        """Wrap *error* in an :class:`Err`."""
        return Err(error)


# ── Ok ────────────────────────────────────────────────────────


@final
class Ok(Generic[T], Result[T, Any]):
    """Represents a successful outcome carrying a value of type *T*."""

    __match_args__ = ("value",)
    __slots__ = ("_value",)

    def __init__(self, value: T) -> None:
        """Wrap *value* as an Ok result."""
        self._value = value

    @property
    def value(self) -> T:
        """Return the wrapped success value."""
        return self._value

    def is_ok(self) -> bool:
        """Return ``True`` — this is an :class:`Ok` value."""
        return True

    def is_err(self) -> bool:
        """Return ``False`` — this is not an :class:`Err`."""
        return False

    def unwrap(self) -> T:
        """Return the wrapped success value."""
        return self._value

    def unwrap_or(self, default: T) -> T:
        """Return the wrapped value, ignoring *default*."""
        return self._value

    def unwrap_or_else(self, f: Callable[[Any], T]) -> T:
        """Return the wrapped value, ignoring the fallback."""
        return self._value

    def unwrap_err(self) -> NoReturn:
        """Raise :class:`UnwrapError` — this is not an :class:`Err`."""
        raise UnwrapError(
            f"Called unwrap_err() on an Ok value: {self._value!r}",
            self._value,
        )

    def expect(self, msg: str) -> T:
        """Return the wrapped value, ignoring *msg*."""
        return self._value

    def expect_err(self, msg: str) -> NoReturn:
        """Raise :class:`UnwrapError` with *msg* — this is not an :class:`Err`."""
        raise UnwrapError(f"{msg}: {self._value!r}", self._value)

    def map(self, f: Callable[[T], T2]) -> Ok[T2]:
        """Apply *f* to the wrapped value."""
        return Ok(f(self._value))

    def map_err(self, f: Callable[[Any], E2]) -> Ok[T]:
        """Return ``self`` — no error to transform."""
        return self

    def and_then(self, f: Callable[[T], Result[T2, E2]]) -> Result[T2, E2]:
        """Apply *f* to the wrapped value, chaining a new Result."""
        return f(self._value)

    def or_else(self, f: Callable[[Any], Result[T, E2]]) -> Ok[T]:
        """Return ``self`` — no error to recover from."""
        return self

    def fold(self, on_ok: Callable[[T], U], on_err: Callable[[Any], U]) -> U:
        """Apply *on_ok* to the wrapped value."""
        return on_ok(self._value)

    def __iter__(self) -> Iterator[T]:
        """Yield the wrapped value."""
        yield self._value

    def __bool__(self) -> bool:
        """Return ``True`` — an :class:`Ok` is truthy."""
        return True

    def __repr__(self) -> str:
        """Return a string representation."""
        return f"Ok({self._value!r})"

    def __eq__(self, other: object) -> bool:
        """Equality check — compares wrapped values."""
        if not isinstance(other, Ok):
            return NotImplemented
        try:
            return bool(self._value == other._value)
        except TypeError:
            logger.debug(
                "Ok.__eq__: values not comparable: %r vs %r",
                type(self._value).__name__,
                type(other._value).__name__,
            )
            return False

    def __hash__(self) -> int:
        """Hash based on the wrapped value."""
        return hash((True, self._value))


# ── Err ───────────────────────────────────────────────────────


@final
class Err(Generic[E], Result[Any, E]):
    """Represents a failed outcome carrying an error of type *E*."""

    __match_args__ = ("error",)
    __slots__ = ("_error",)

    def __init__(self, error: E) -> None:
        """Wrap *error* as an Err result."""
        self._error = error

    @property
    def error(self) -> E:
        """Return the wrapped error value."""
        return self._error

    def is_ok(self) -> bool:
        """Return ``False`` — this is not an :class:`Ok`."""
        return False

    def is_err(self) -> bool:
        """Return ``True`` — this is an :class:`Err` value."""
        return True

    def unwrap(self) -> NoReturn:
        """Raise :class:`UnwrapError` — cannot unwrap an error."""
        raise UnwrapError(
            f"Called unwrap() on an Err value: {self._error!r}",
            self._error,
        )

    def unwrap_or(self, default: Any) -> Any:
        """Return *default*, discarding the wrapped error."""
        return default

    def unwrap_or_else(self, f: Callable[[E], Any]) -> Any:
        """Compute a fallback value via *f* applied to the wrapped error."""
        return f(self._error)

    def unwrap_err(self) -> E:
        """Return the wrapped error value."""
        return self._error

    def expect(self, msg: str) -> NoReturn:
        """Raise :class:`UnwrapError` with *msg* — cannot unwrap an error."""
        raise UnwrapError(f"{msg}: {self._error!r}", self._error)

    def expect_err(self, msg: str) -> E:
        """Return the wrapped error, ignoring *msg*."""
        return self._error

    def map(self, f: Callable[[Any], T2]) -> Err[E]:
        """Return ``self`` — no value to transform."""
        return self

    def map_err(self, f: Callable[[E], E2]) -> Err[E2]:
        """Apply *f* to the wrapped error."""
        return Err(f(self._error))

    def and_then(self, f: Callable[[Any], Result[T2, E]]) -> Err[E]:
        """Return ``self`` — no value to chain with."""
        return self

    def or_else(self, f: Callable[[E], Result[T2, E2]]) -> Result[T2, E2]:
        """Apply *f* to the wrapped error for recovery."""
        return f(self._error)

    def find_err(self) -> E:
        """Return the wrapped error value."""
        return self._error

    def fold(self, on_ok: Callable[[Any], U], on_err: Callable[[E], U]) -> U:
        """Apply *on_err* to the wrapped error."""
        return on_err(self._error)

    def __iter__(self) -> Iterator[Any]:
        """Return an empty iterator — no value to yield."""
        return iter(())

    def __bool__(self) -> bool:
        """Return ``False`` — an :class:`Err` is falsy."""
        return False

    def __repr__(self) -> str:
        """Return a string representation."""
        return f"Err({self._error!r})"

    def __eq__(self, other: object) -> bool:
        """Equality check — compares wrapped errors."""
        if not isinstance(other, Err):
            return NotImplemented
        try:
            return bool(self._error == other._error)
        except TypeError:
            logger.debug(
                "Err.__eq__: errors not comparable: %r vs %r",
                type(self._error).__name__,
                type(other._error).__name__,
            )
            return False

    def __hash__(self) -> int:
        """Hash based on the wrapped error."""
        return hash((False, self._error))
