"""Tests for shared/telemetry.py — OpenTelemetry lifecycle."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from shared.telemetry import (
    _DEFAULT_SAMPLE_RATE,
    _HAS_OTEL,
    _effective_sample_rate,
    init_telemetry,
    shutdown_telemetry,
)


class TestSamplingRatio:
    def test_default_sample_rate_is_0_1(self) -> None:
        assert _DEFAULT_SAMPLE_RATE == 0.1

    def test_defaults_to_const(self) -> None:
        assert _effective_sample_rate(0.9) == 0.9

    @patch.dict("os.environ", {"OTEL_TRACES_SAMPLE_RATIO": "0.25"}, clear=False)
    def test_env_override_wins(self) -> None:
        assert _effective_sample_rate(0.9) == 0.25

    @patch.dict("os.environ", {"OTEL_TRACES_SAMPLE_RATIO": "not-a-number"}, clear=False)
    def test_invalid_env_falls_back(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level("WARNING"):
            assert _effective_sample_rate(0.7) == 0.7
        assert "Invalid OTEL_TRACES_SAMPLE_RATIO" in caplog.text

    @patch.dict("os.environ", {"OTEL_TRACES_SAMPLE_RATIO": "3.0"}, clear=False)
    def test_ratio_clamped_above(self) -> None:
        assert _effective_sample_rate(0.9) == 1.0

    @patch.dict("os.environ", {"OTEL_TRACES_SAMPLE_RATIO": "-1.0"}, clear=False)
    def test_ratio_clamped_below(self) -> None:
        assert _effective_sample_rate(0.9) == 0.0

    def test_blank_env_no_override(self) -> None:
        assert _effective_sample_rate(0.333) == 0.333


class TestInitTelemetry:
    @patch("shared.telemetry._HAS_OTEL", False)
    def test_noop_when_not_installed(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level("INFO")
        init_telemetry()
        assert "not installed" in caplog.text

    @patch("shared.telemetry.OTLPSpanExporter")
    @patch("shared.telemetry.BatchSpanProcessor")
    @patch("shared.telemetry.TracerProvider")
    @patch("shared.telemetry.ParentBasedTraceIdRatio")
    @patch("shared.telemetry.otel_trace")
    def test_happy_path(
        self,
        mock_trace,
        mock_sampler,
        mock_provider,
        mock_processor,
        mock_exporter,
        caplog: pytest.LogCaptureFixture,
        monkeypatch,
    ) -> None:
        caplog.set_level("INFO")
        monkeypatch.delenv("OTEL_TRACES_EXPORTER", raising=False)
        init_telemetry(service_name="test-svc", otlp_endpoint="http://otel:4318/v1/traces", sample_rate=0.5)
        mock_provider.assert_called_once()
        mock_exporter.assert_called_once_with(endpoint="http://otel:4318/v1/traces")
        mock_trace.set_tracer_provider.assert_called_once()
        assert "OTel initialised" in caplog.text

    @patch("shared.telemetry.OTLPSpanExporter")
    @patch("shared.telemetry.BatchSpanProcessor")
    @patch("shared.telemetry.TracerProvider")
    @patch("shared.telemetry.ParentBasedTraceIdRatio")
    @patch("shared.telemetry.otel_trace")
    def test_disabled_without_configured_endpoint(
        self,
        mock_trace,
        mock_sampler,
        mock_provider,
        mock_processor,
        mock_exporter,
        monkeypatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        caplog.set_level("INFO")
        monkeypatch.delenv("OTEL_TRACES_EXPORTER", raising=False)
        monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
        monkeypatch.delenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", raising=False)
        init_telemetry()
        mock_exporter.assert_not_called()
        mock_trace.set_tracer_provider.assert_not_called()
        assert "Tracing export disabled" in caplog.text

    @patch("shared.telemetry.OTLPSpanExporter")
    @patch("shared.telemetry.BatchSpanProcessor")
    @patch("shared.telemetry.TracerProvider")
    @patch("shared.telemetry.ParentBasedTraceIdRatio")
    @patch("shared.telemetry.otel_trace")
    def test_env_endpoint_enables_export(
        self,
        mock_trace,
        mock_sampler,
        mock_provider,
        mock_processor,
        mock_exporter,
        monkeypatch,
    ) -> None:
        monkeypatch.delenv("OTEL_TRACES_EXPORTER", raising=False)
        monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://otel:4318/v1/traces")
        init_telemetry()
        mock_exporter.assert_called_once_with(endpoint="http://otel:4318/v1/traces")

    @patch("shared.telemetry.OTLPSpanExporter")
    @patch("shared.telemetry.BatchSpanProcessor")
    @patch("shared.telemetry.TracerProvider")
    @patch("shared.telemetry.ParentBasedTraceIdRatio")
    @patch("shared.telemetry.otel_trace")
    def test_explicit_otlp_exporter_uses_localhost_default(
        self,
        mock_trace,
        mock_sampler,
        mock_provider,
        mock_processor,
        mock_exporter,
        monkeypatch,
    ) -> None:
        monkeypatch.setenv("OTEL_TRACES_EXPORTER", "otlp")
        monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
        monkeypatch.delenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", raising=False)
        init_telemetry()
        mock_exporter.assert_called_once_with(endpoint="http://localhost:4318/v1/traces")

    @patch("shared.telemetry.OTLPSpanExporter")
    @patch("shared.telemetry.BatchSpanProcessor")
    @patch("shared.telemetry.TracerProvider")
    @patch("shared.telemetry.ParentBasedTraceIdRatio")
    @patch("shared.telemetry.otel_trace")
    def test_service_name_env_override(
        self,
        mock_trace,
        mock_sampler,
        mock_provider,
        mock_processor,
        mock_exporter,
        monkeypatch,
    ) -> None:
        monkeypatch.setenv("OTEL_SERVICE_NAME", "env-override")
        monkeypatch.delenv("OTEL_TRACES_EXPORTER", raising=False)
        monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://otel:4318/v1/traces")
        init_telemetry(service_name="arg-name")
        resource = mock_provider.call_args[1]["resource"]
        attrs = resource._attributes if hasattr(resource, "_attributes") else {}
        assert attrs.get("service.name") == "env-override" or attrs.get("service.name") == "env-override"

    @patch("shared.telemetry.OTLPSpanExporter")
    @patch("shared.telemetry.BatchSpanProcessor")
    @patch("shared.telemetry.TracerProvider")
    @patch("shared.telemetry.ParentBasedTraceIdRatio")
    @patch("shared.telemetry.otel_trace")
    def test_env_sample_ratio_does_not_flood_collector(
        self,
        mock_trace,
        mock_sampler,
        mock_provider,
        mock_processor,
        mock_exporter,
        monkeypatch,
    ) -> None:
        monkeypatch.setenv("OTEL_TRACES_SAMPLE_RATIO", "0.05")
        monkeypatch.delenv("OTEL_TRACES_EXPORTER", raising=False)
        monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://otel:4318/v1/traces")
        init_telemetry(service_name="test-svc", sample_rate=0.5)
        mock_sampler.assert_called_once_with(0.05)


class TestShutdownTelemetry:
    @patch("shared.telemetry._HAS_OTEL", False)
    def test_noop_when_not_installed(self) -> None:
        shutdown_telemetry()

    @patch("shared.telemetry.otel_trace")
    def test_shutdown_called(self, mock_trace, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level("INFO")
        shutdown_telemetry()
        mock_trace.get_tracer_provider().shutdown.assert_called_once()

    @patch("shared.telemetry.otel_trace")
    def test_shutdown_exception_handled(self, mock_trace) -> None:
        mock_trace.get_tracer_provider().shutdown.side_effect = RuntimeError("oops")
        shutdown_telemetry()


class TestModuleConstants:
    def test_has_otel_is_bool(self) -> None:
        assert isinstance(_HAS_OTEL, bool)
