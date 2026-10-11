"""Additional tests for shared/tracing.py to increase coverage."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from shared.tracing import extract_trace_context, get_tracer, inject_trace_context, span


@pytest.mark.skipif(True, reason="No-op classes only exist when OTEL is not installed")
class TestGetTracerNoOtel:
    pass


class TestSpanContextManager:
    @patch("shared.tracing._HAS_OTEL", True)
    @patch("shared.tracing.otel_trace")
    def test_with_attributes(self, mock_trace) -> None:
        mock_span = MagicMock()
        mock_tracer = MagicMock()
        mock_tracer.start_as_current_span.return_value.__enter__.return_value = mock_span
        mock_trace.get_tracer.return_value = mock_tracer

        tracer = get_tracer("test")
        with span(tracer, "op", {"key": "val"}) as s:
            mock_span.set_attribute.assert_called_once_with("key", "val")
            assert s == mock_span

    @patch("shared.tracing._HAS_OTEL", True)
    @patch("shared.tracing.otel_trace")
    def test_without_attributes(self, mock_trace) -> None:
        mock_span = MagicMock()
        mock_tracer = MagicMock()
        mock_tracer.start_as_current_span.return_value.__enter__.return_value = mock_span
        mock_trace.get_tracer.return_value = mock_tracer

        tracer = get_tracer("test")
        with span(tracer, "op") as s:
            mock_span.set_attribute.assert_not_called()

    def test_noop_fallback_skipped(self) -> None:
        pass


class TestInjectTraceContext:
    @patch("shared.tracing._HAS_OTEL", True)
    @patch("shared.tracing.inject")
    def test_injects_when_otel_available(self, mock_inject) -> None:
        carrier = {"existing": "val"}
        result = inject_trace_context(carrier)
        mock_inject.assert_called_once_with(carrier)
        assert result is carrier

    @patch("shared.tracing._HAS_OTEL", False)
    def test_noop_when_no_otel(self) -> None:
        carrier = {"key": "val"}
        result = inject_trace_context(carrier)
        assert result == carrier


class TestExtractTraceContext:
    @patch("shared.tracing._HAS_OTEL", True)
    @patch("shared.tracing.extract")
    def test_extracts_when_otel_and_carrier(self, mock_extract) -> None:
        mock_extract.return_value = {"traceparent": "val"}
        result = extract_trace_context({"incoming": "header"})
        mock_extract.assert_called_once()
        assert result == {"traceparent": "val"}

    @patch("shared.tracing._HAS_OTEL", True)
    def test_returns_empty_when_no_carrier(self) -> None:
        result = extract_trace_context(None)
        assert result == {}

    @patch("shared.tracing._HAS_OTEL", False)
    def test_returns_empty_dict_when_no_otel(self) -> None:
        result = extract_trace_context({"key": "val"})
        assert result == {}
