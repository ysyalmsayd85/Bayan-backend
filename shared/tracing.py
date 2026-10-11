"""shared/tracing.py — Distributed tracing via OpenTelemetry.

Provides a thin wrapper around OpenTelemetry's ``trace`` API so that
use cases and adapters can emit spans without depending on the SDK
directly.  When OpenTelemetry is not installed, all calls degrade to
no-ops so the system runs without it (optional dependency).

Usage
-----
    from shared.tracing import get_tracer, span

    tracer = get_tracer("harvest")
    with span(tracer, "scrape_book") as s:
        s.set_attribute("book_id", str(book_id))
        ...
"""

from __future__ import annotations

import logging
from collections.abc import Generator
from contextlib import contextmanager
from typing import Any

logger = logging.getLogger(__name__)

try:
    from opentelemetry import trace as otel_trace
    from opentelemetry.propagate import extract, inject
    from opentelemetry.trace import Span, Tracer

    _HAS_OTEL = True
except ImportError:
    _HAS_OTEL = False

    # Fallback types when OpenTelemetry is not installed.
    class _NoopSpan:
        def set_attribute(self, key: str, value: Any) -> None: ...
        def set_status(self, code: Any, description: str | None = None) -> None: ...
        def add_event(self, name: str, attributes: dict[str, Any] | None = None) -> None: ...
        def end(self) -> None: ...
        def is_recording(self) -> bool:
            return False

    class _NoopTracer:
        def start_span(self, name: str, **kwargs: Any) -> _NoopSpan:
            return _NoopSpan()

        def start_as_current_span(self, name: str, **kwargs: Any) -> Any:
            return _contextmanager_noop()

    @contextmanager
    def _contextmanager_noop() -> Generator[_NoopSpan, None, None]:
        yield _NoopSpan()

    otel_trace = None  # type: ignore[assignment]
    Span = _NoopSpan  # type: ignore[misc]
    Tracer = _NoopTracer  # type: ignore[misc]

    def extract(carrier: dict[str, str] | None = None) -> dict[str, str]:
        return carrier or {}

    def inject(carrier: dict[str, str]) -> dict[str, str]:
        return carrier


def get_tracer(name: str, version: str = "") -> Any:
    """Return an OpenTelemetry tracer for *name*, or a no-op fallback."""
    if _HAS_OTEL and otel_trace is not None:
        return otel_trace.get_tracer(name, version)
    return _NoopTracer()


@contextmanager
def span(
    tracer: Any,
    name: str,
    attributes: dict[str, Any] | None = None,
) -> Generator[Any, None, None]:
    """Context manager wrapping ``tracer.start_as_current_span``.

    Usage::

        tracer = get_tracer("my_module")
        with span(tracer, "do_work", {"item_id": "123"}) as s:
            result = do_work()
            s.set_attribute("result_size", len(result))
    """
    if _HAS_OTEL:
        with tracer.start_as_current_span(name) as s:
            if attributes:
                for k, v in attributes.items():
                    s.set_attribute(k, v)
            yield s
    else:
        yield _NoopSpan()


def inject_trace_context(carrier: dict[str, str]) -> dict[str, str]:
    """Inject W3C trace context into *carrier* dict (for HTTP headers).

    Usage::

        headers = {"Content-Type": "application/json"}
        inject_trace_context(headers)
        await session.post(url, headers=headers)
    """
    if _HAS_OTEL:
        inject(carrier)
    return carrier


def extract_trace_context(carrier: dict[str, str] | None) -> dict[str, str]:
    """Extract W3C trace context from *carrier* (e.g. incoming HTTP headers).

    Returns a dict that can be used as parent context for new spans.
    """
    if _HAS_OTEL and carrier:
        return extract(carrier)  # type: ignore[return-value]
    return {}
