"""Tests for shared/logging_config.py — configure_logging and helpers."""

from __future__ import annotations

import io
import json
import logging
from pathlib import Path

import pytest

from shared.logging_config import (
    _TEXT_FORMAT,
    _CorrelationFilter,
    _JsonFormatter,
    clear_request_id,
    clear_trace_context,
    configure_logging,
    get_logger,
    get_request_id,
    set_request_id,
    set_trace_context,
)

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")


class TestJsonFormatter:
    """Tests for the internal _JsonFormatter."""

    def test_format_basic(self) -> None:
        fmt = _JsonFormatter()
        record = logging.LogRecord(
            "test_logger",
            logging.INFO,
            "/path/to/file.py",
            42,
            "hello %s",
            ("world",),
            None,
        )
        output = json.loads(fmt.format(record))
        assert output["level"] == "INFO"
        assert output["logger"] == "test_logger"
        assert output["msg"] == "hello world"
        assert "ts" in output
        assert "exc" not in output

    def test_format_with_exception(self) -> None:
        fmt = _JsonFormatter()
        try:
            raise ValueError("boom")
        except ValueError:
            import sys

            exc_info = sys.exc_info()
        record = logging.LogRecord(
            "test",
            logging.ERROR,
            "f.py",
            1,
            "err",
            (),
            exc_info=exc_info,
        )
        output = json.loads(fmt.format(record))
        assert "exc" in output
        assert "boom" in output["exc"]


class TestConfigureLogging:
    """Tests for configure_logging."""

    def _reset(self) -> None:
        import shared.logging_config as lc

        lc._CONFIGURED = False
        root = logging.getLogger()
        root.handlers.clear()
        root.setLevel(logging.NOTSET)
        for name in ("telegram", "httpx", "httpcore", "hpack"):
            logging.getLogger(name).setLevel(logging.NOTSET)

    def test_called_twice_is_noop(self) -> None:
        self._reset()
        configure_logging(log_file=False)
        root = logging.getLogger()
        count = len(root.handlers)
        configure_logging(log_file=False)
        assert len(root.handlers) == count

    def test_log_file_false_disables_file_handler(self) -> None:
        self._reset()
        configure_logging(log_file=False)
        root = logging.getLogger()
        handler_types = [type(h).__name__ for h in root.handlers]
        assert "RotatingFileHandler" not in handler_types

    def test_json_format(self) -> None:
        self._reset()
        configure_logging(enable_json=True, log_file=False)
        root = logging.getLogger()
        stream_handler = root.handlers[0]
        assert isinstance(stream_handler.formatter, _JsonFormatter)

    def test_text_format(self) -> None:
        self._reset()
        configure_logging(enable_json=False, log_file=False)
        root = logging.getLogger()
        stream_handler = root.handlers[0]
        assert not isinstance(stream_handler.formatter, _JsonFormatter)

    def test_propagate_telegram_true_keeps_verbose(self) -> None:
        self._reset()
        configure_logging(propagate_telegram=True, log_file=False)
        telegram_logger = logging.getLogger("telegram")
        assert telegram_logger.level == logging.NOTSET

    def test_propagate_telegram_false_sets_warning(self) -> None:
        self._reset()
        configure_logging(propagate_telegram=False, log_file=False)
        telegram_logger = logging.getLogger("telegram")
        assert telegram_logger.level == logging.WARNING

    def test_log_file_path(self, tmp_path: Path) -> None:
        self._reset()
        log_path = tmp_path / "test.log"
        configure_logging(log_file=log_path)
        root = logging.getLogger()
        file_handlers = [h for h in root.handlers if hasattr(h, "baseFilename")]
        assert len(file_handlers) >= 1

    def test_level_from_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._reset()
        monkeypatch.setenv("LOG_LEVEL", "DEBUG")
        configure_logging(log_file=False)
        root = logging.getLogger()
        assert root.level == logging.DEBUG

    def test_level_string(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("LOG_LEVEL", raising=False)
        self._reset()
        configure_logging(level="ERROR", log_file=False)
        root = logging.getLogger()
        assert root.level == logging.ERROR


class TestGetLogger:
    """Tests for get_logger."""

    def test_returns_logger_with_name(self) -> None:
        logger = get_logger("my.module")
        assert logger.name == "my.module"
        assert isinstance(logger, logging.Logger)

    def test_matches_stdlib(self) -> None:
        assert get_logger("x") is logging.getLogger("x")


class TestCorrelation:
    """Cross-cutting tests for request/trace correlation on log records."""

    def test_request_id_helpers(self) -> None:
        assert get_request_id() == ""
        set_request_id("abc123")
        try:
            assert get_request_id() == "abc123"
        finally:
            clear_request_id()
        assert get_request_id() == ""

    def test_trace_context_helpers(self) -> None:
        clear_trace_context()
        record = logging.LogRecord("correlation.ctx", logging.INFO, "f.py", 1, "msg", (), None)
        set_trace_context("t" * 32, "s" * 16)
        try:
            _CorrelationFilter().filter(record)
            assert record.trace_id == "t" * 32
            assert record.span_id == "s" * 16
        finally:
            clear_trace_context()
            _CorrelationFilter().filter(record)
        assert record.trace_id == "-"
        assert record.span_id == "-"

    def test_text_record_includes_request_id(self) -> None:
        buf = io.StringIO()
        handler = logging.StreamHandler(buf)
        handler.setFormatter(logging.Formatter(_TEXT_FORMAT, datefmt=""))
        handler.addFilter(_CorrelationFilter())
        logger = logging.getLogger("correlation.test")
        logger.addHandler(handler)
        logger.propagate = False
        logger.setLevel(logging.INFO)
        try:
            set_request_id("req-xyz")
            logger.info("hello")
        finally:
            clear_request_id()
            logger.removeHandler(handler)
        assert "req-xyz" in buf.getvalue()

    def test_text_record_includes_trace_ids(self) -> None:
        buf = io.StringIO()
        handler = logging.StreamHandler(buf)
        handler.setFormatter(logging.Formatter(_TEXT_FORMAT, datefmt=""))
        handler.addFilter(_CorrelationFilter())
        logger = logging.getLogger("correlation.trace")
        logger.addHandler(handler)
        logger.propagate = False
        logger.setLevel(logging.INFO)
        try:
            set_trace_context("t" * 32, "s" * 16)
            logger.info("hello")
        finally:
            clear_trace_context()
            logger.removeHandler(handler)
        assert ("t" * 32) in buf.getvalue()

    def test_json_record_includes_correlation(self) -> None:
        fmt = _JsonFormatter()
        record = logging.LogRecord(
            "correlation.json",
            logging.INFO,
            "f.py",
            1,
            "msg",
            (),
            None,
        )
        _CorrelationFilter().filter(record)
        output = json.loads(fmt.format(record))
        assert output["request_id"] in ("-", "")
        set_request_id("req-json")
        try:
            _CorrelationFilter().filter(record)
        finally:
            clear_request_id()
            _CorrelationFilter().filter(record)
        output = json.loads(fmt.format(record))
        assert output["request_id"] == "-"
        assert "trace_id" in output
        assert "span_id" in output

    def test_json_extra_excludes_correlation_keys(self) -> None:
        fmt = _JsonFormatter()
        record = logging.LogRecord(
            "correlation.extra",
            logging.INFO,
            "f.py",
            1,
            "msg",
            (),
            None,
        )
        _CorrelationFilter().filter(record)
        record.user_id = "u-1"
        output = json.loads(fmt.format(record))
        assert output.get("extra") == {"user_id": "u-1"}
        assert "request_id" not in output["extra"]
        assert "trace_id" not in output["extra"]
        assert "span_id" not in output["extra"]
