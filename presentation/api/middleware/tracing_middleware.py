"""presentation/api/middleware/tracing_middleware.py — OTel HTTP request tracing.

Creates a root span for every incoming HTTP request with method, path,
status code, and error details.  Integrates with the existing
correlation-id / trace-context middleware in ``observability.py``.
"""

from __future__ import annotations

import time

from fastapi import FastAPI, Request, Response

from shared.tracing import get_tracer, span

_HTTP_TRACER = get_tracer("bayan.http")


def setup_tracing_middleware(app: FastAPI) -> None:
    """Wire the OTel HTTP tracing middleware into *app*."""

    @app.middleware("http")
    async def _otel_http_middleware(request: Request, call_next) -> Response:
        method = request.method
        path = request.url.path
        start = time.monotonic()

        with span(_HTTP_TRACER, f"{method} {path}") as s:
            s.set_attribute("http.method", method)
            s.set_attribute("http.url", str(request.url))
            s.set_attribute("http.target", path)
            s.set_attribute("http.host", request.url.hostname or "")
            s.set_attribute("http.scheme", request.url.scheme)

            try:
                response = await call_next(request)
                elapsed = time.monotonic() - start
                s.set_attribute("http.status_code", response.status_code)
                s.set_attribute("http.request_content_length", request.headers.get("content-length", 0))
                s.set_attribute("http.duration_ms", round(elapsed * 1000, 1))

                if response.status_code >= 500 or response.status_code >= 400:
                    s.set_status(otel_status_code("ERROR"))
                else:
                    s.set_status(otel_status_code("OK"))

                return response
            except BaseException as exc:
                elapsed = time.monotonic() - start
                s.set_attribute("http.status_code", 500)
                s.set_attribute("http.duration_ms", round(elapsed * 1000, 1))
                s.set_status(otel_status_code("ERROR"))
                s.record_exception(exc)
                raise


def otel_status_code(code: str) -> object:
    """Return an OTel StatusCode enum value or a no-op fallback."""
    try:
        from opentelemetry.trace.status import StatusCode

        return getattr(StatusCode, code, StatusCode.UNSET)
    except ImportError:
        return None
