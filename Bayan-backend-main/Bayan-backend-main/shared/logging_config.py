"""Single entry-point for process-wide logging configuration.

RotatingFileHandler prevents unbounded disk growth (10 MB per file, 5 backups).

Design rules:
  - Call ``configure_logging()`` exactly once at process startup.
  - All other modules use ``logging.getLogger(__name__)`` normally.
  - Zero external dependencies — stdlib only.
  - Structured JSON handler is opt-in via ``enable_json=True``.
"""

from __future__ import annotations

import contextvars
import json
import logging
import logging.handlers
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from config.branding import APP_SLUG

__all__ = [
    "JSON_LOGS",
    "clear_request_id",
    "configure_logging",
    "get_logger",
    "get_request_id",
    "set_request_id",
]

# ── Public sentinel — readable by other modules ───────────────
#   Honour the LOG_FORMAT=json env-var so container deployments
#   can switch to structured output without a code change.
JSON_LOGS: bool = os.environ.get("LOG_FORMAT", "").lower() == "json"

# ── Internal state ────────────────────────────────────────────
_CONFIGURED: bool = False

# ── Constants ─────────────────────────────────────────────────
_LOG_DIR: Path = Path(os.environ.get("LOG_DIR", "."))
_LOG_FILE: Path = _LOG_DIR / f"{APP_SLUG}.log"
_MAX_BYTES: int = 10 * 1024 * 1024  # 10 MB per file
_BACKUP_COUNT: int = 5  # keeps bayan.log.1 … bayan.log.5
_DEFAULT_LEVEL: int = logging.INFO

# Human-readable format used by StreamHandler + RotatingFileHandler
_TEXT_FORMAT: str = "%(asctime)s | %(levelname)-8s | %(name)s | %(request_id)s %(trace_id)s | %(message)s"
_DATE_FORMAT: str = "%Y-%m-%dT%H:%M:%S"

# ── Per-request correlation (MDC-style) ─────────────────────
# Request IDs flow from the API middleware via these contextvars so every
# log record emitted during a request carries them without threading them
# through every call site.   Contextvars are per asyncio task — safe under
# concurrent requests and multi-worker uvicorn.
_REQUEST_ID: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="")
_TRACE_ID: contextvars.ContextVar[str] = contextvars.ContextVar("trace_id", default="")
_SPAN_ID: contextvars.ContextVar[str] = contextvars.ContextVar("span_id", default="")


def set_request_id(request_id: str) -> None:
    """Scope the current task's request-ID (used by middleware)."""
    _REQUEST_ID.set(request_id)


def get_request_id() -> str:
    """Return the current task's request-ID ("" when none is set)."""
    return _REQUEST_ID.get()


def clear_request_id() -> None:
    """Reset the current task's request-ID (call in ``finally`` after a request)."""
    _REQUEST_ID.set("")


def _current_trace_ids() -> tuple[str, str]:
    """Return ``(trace_id, span_id)`` for the current OTel span, or ``("", "")``.

    Both the contextvar values (wired by middleware) and the live OTel
    context are consulted so spans opened after the middleware set the
    contextvars still correlate.
    """
    trace_id = _TRACE_ID.get()
    span_id = _SPAN_ID.get()
    if trace_id and span_id:
        return trace_id, span_id
    try:
        from opentelemetry import trace as _otel_trace
    except ImportError:
        return trace_id, span_id
    span_context = _otel_trace.get_current_span().get_span_context()
    if span_context.is_valid:
        return format(span_context.trace_id, "032x"), format(span_context.span_id, "016x")
    return trace_id, span_id


def set_trace_context(trace_id: str, span_id: str) -> None:
    """Scope trace/span IDs for the current task (wired by the tracing middleware)."""
    _TRACE_ID.set(trace_id)
    _SPAN_ID.set(span_id)


def clear_trace_context() -> None:
    """Reset the current task's trace/span IDs."""
    _TRACE_ID.set("")
    _SPAN_ID.set("")


class _CorrelationFilter(logging.Filter):
    """Attach ``request_id`` / ``trace_id`` / ``span_id`` to every record.

    Attached to every handler created by :func:`configure_logging` so both
    the text and JSON formatters can rely on the attributes being present.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        request_id, span_id = _REQUEST_ID.get(), _SPAN_ID.get()
        trace_id = _TRACE_ID.get()
        if not (trace_id and span_id):
            trace_id, span_id = _current_trace_ids()
        record.request_id = request_id or "-"
        record.trace_id = trace_id or "-"
        record.span_id = span_id or "-"
        return True


# ── JSON formatter ────────────────────────────────────────────


class _JsonFormatter(logging.Formatter):
    """Emit one JSON object per log line.

    Fields emitted:
        ts        — ISO-8601 UTC timestamp
        level     — DEBUG / INFO / WARNING / ERROR / CRITICAL
        logger    — logger name (module path)
        msg       — formatted message
        exc       — exception traceback string (only when present)
        extra     — any extra keys attached via `extra={...}`
    """

    _RESERVED: frozenset[str] = frozenset(logging.LogRecord("", 0, "", 0, "", (), None).__dict__.keys())

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
            "trace_id": getattr(record, "trace_id", "-"),
            "span_id": getattr(record, "span_id", "-"),
        }

        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        elif record.exc_text:
            payload["exc"] = record.exc_text

        # Attach caller-supplied extra keys (correlation fields are emitted
        # above, so they are excluded here to avoid duplication).
        correlation_keys = frozenset({"request_id", "trace_id", "span_id"})
        extra = {
            k: v
            for k, v in record.__dict__.items()
            if k not in self._RESERVED and not k.startswith("_") and k not in correlation_keys
        }
        if extra:
            payload["extra"] = extra

        return json.dumps(payload, ensure_ascii=False, default=str)


# ── Public API ────────────────────────────────────────────────


def configure_logging(
    level: int | str = _DEFAULT_LEVEL,
    *,
    log_file: Path | str | bool | None = None,
    enable_json: bool = JSON_LOGS,
    propagate_telegram: bool = False,
) -> None:
    """Configure process-wide logging.

    Safe to call multiple times; only the first invocation has any effect.

    Parameters
    ----------
    level:
        Root log level.  Accepts ``logging.INFO`` or string ``"INFO"``.
        Overridden by the ``LOG_LEVEL`` environment variable when set.
    log_file:
        Where to write the rotating log file.

        - ``None`` (default)   → ``./{APP_SLUG}.log`` (or ``$LOG_DIR/{APP_SLUG}.log``).
        - ``Path`` or ``str``  → use that exact path.
        - ``False``            → disable file logging entirely (useful in tests).
    enable_json:
        When ``True``, both handlers emit NDJSON instead of plain text.
        Defaults to ``True`` when ``LOG_FORMAT=json`` is set in the
        environment.
    propagate_telegram:
        When ``False`` (default), the ``telegram`` and ``httpx``
        loggers are set to WARNING to suppress the chatty PTB output
        that floods logs during normal operation.

    """
    global _CONFIGURED
    if _CONFIGURED:
        return
    _CONFIGURED = True

    # ── Resolve level ─────────────────────────────────────────
    env_level = os.environ.get("LOG_LEVEL", "")
    if env_level:
        level = env_level.upper()

    numeric_level: int = level if isinstance(level, int) else getattr(logging, level, _DEFAULT_LEVEL)

    # ── Choose formatter ──────────────────────────────────────
    formatter: logging.Formatter = (
        _JsonFormatter() if enable_json else logging.Formatter(_TEXT_FORMAT, datefmt=_DATE_FORMAT)
    )

    # ── Root logger ───────────────────────────────────────────
    root = logging.getLogger()
    root.setLevel(numeric_level)
    # Remove any handlers added by a previous basicConfig call
    root.handlers.clear()

    # ── Handler 1: stdout stream ──────────────────────────────
    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    stream_handler.setLevel(numeric_level)
    stream_handler.addFilter(_CorrelationFilter())
    root.addHandler(stream_handler)

    # ── Handler 2: rotating file ──────────────────────────────
    # Determine the file destination *before* we decide whether to attach
    # the handler — keeps the conditional logic linear.
    file_logging_disabled: bool = log_file is False
    resolved_log_file: Path = (
        _LOG_FILE if log_file is None or log_file is False else Path(log_file)  # type: ignore[arg-type]  # narrowed by branches above
    )

    if not file_logging_disabled:
        try:
            resolved_log_file.parent.mkdir(parents=True, exist_ok=True)
            file_handler = logging.handlers.RotatingFileHandler(
                filename=resolved_log_file,
                maxBytes=_MAX_BYTES,
                backupCount=_BACKUP_COUNT,
                encoding="utf-8",
                delay=True,  # don't create the file until first write
            )
            file_handler.setFormatter(formatter)
            file_handler.setLevel(numeric_level)
            file_handler.addFilter(_CorrelationFilter())
            root.addHandler(file_handler)
        except OSError as exc:
            # Non-fatal: continue without file logging, record why
            logging.getLogger(__name__).debug(
                "File logging disabled — cannot open %s: %s",
                resolved_log_file,
                exc,
            )

    # ── Silence noisy third-party loggers ────────────────────
    if not propagate_telegram:
        for noisy in ("telegram", "httpx", "httpcore", "hpack"):
            logging.getLogger(noisy).setLevel(logging.WARNING)

    logging.getLogger(__name__).debug(
        "Logging configured — level=%s file=%s json=%s",
        logging.getLevelName(numeric_level),
        "disabled" if file_logging_disabled else resolved_log_file,
        enable_json,
    )


def get_logger(name: str) -> logging.Logger:
    """Return a logger matching *name* — identical to ``logging.getLogger(name)``.

    Prefer ``logging.getLogger(__name__)`` in most modules; use
    this helper only when the name is dynamic or constructed at
    runtime.
    """
    return logging.getLogger(name)
