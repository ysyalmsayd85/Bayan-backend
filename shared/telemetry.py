"""shared/telemetry.py — OpenTelemetry lifecycle for the Bayan system.

Provides ``init_telemetry`` / ``shutdown_telemetry`` that set up the
global ``TracerProvider`` with an OTLP HTTP exporter.  When the
OpenTelemetry SDK is not installed all calls degrade to no-ops so the
system runs without it (optional dependency).

Configuration (environment variables)
-------------------------------------
``OTEL_EXPORTER_OTLP_ENDPOINT``
    OTLP HTTP exporter endpoint.  When neither the argument nor this env var
    (nor ``OTEL_EXPORTER_OTLP_TRACES_ENDPOINT``) is set, tracing export is
    disabled — a local collector is never assumed.
``OTEL_SERVICE_NAME``
    Overrides *service_name* passed to ``init_telemetry``.
``OTEL_TRACES_SAMPLE_RATIO``
    Trace sampling ratio (0.0–1.0).  Overrides the *sample_rate* argument
    when set.  Defaults to ``0.1`` (10 %) to keep collector load sane.
``APP_VERSION``
    Injected as ``service.version`` resource attribute.
"""

from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)

try:
    from opentelemetry import trace as otel_trace
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor
    from opentelemetry.sdk.trace.sampling import ParentBasedTraceIdRatio

    _HAS_OTEL = True
except ImportError:
    _HAS_OTEL = False

# F-16: default sampling ratio is 0.1 (not 1.0) so a mis-configured deployment
# does not flood the collector with 100 % of traces.
_DEFAULT_SAMPLE_RATE: float = 0.1


def _effective_sample_rate(sample_rate: float) -> float:
    """Resolve the sample ratio from the env override, else *sample_rate*.

    ``OTEL_TRACES_SAMPLE_RATIO`` wins when set.  Invalid values fall back
    to the passed/default ratio, and the result is clamped to [0.0, 1.0].
    """
    raw = os.environ.get("OTEL_TRACES_SAMPLE_RATIO", "").strip()
    if raw:
        try:
            parsed = float(raw)
        except ValueError:
            logger.warning(
                "[Telemetry] Invalid OTEL_TRACES_SAMPLE_RATIO=%r — falling back to %.2f",
                raw,
                sample_rate,
            )
        else:
            sample_rate = parsed
    return max(0.0, min(1.0, sample_rate))


def init_telemetry(
    service_name: str = "bayan-api",
    otlp_endpoint: str | None = None,
    sample_rate: float = _DEFAULT_SAMPLE_RATE,
) -> None:
    """Initialise the global OpenTelemetry ``TracerProvider``.

    Parameters
    ----------
    service_name:
        Value for the ``service.name`` resource attribute.  Overridden by
        the ``OTEL_SERVICE_NAME`` env var if set.
    otlp_endpoint:
        OTLP HTTP exporter endpoint.  Falls back to the
        ``OTEL_EXPORTER_OTLP_ENDPOINT`` / ``OTEL_EXPORTER_OTLP_TRACES_ENDPOINT``
        env vars.  When none of these is set, export stays disabled (a local
        collector is never assumed) — set ``OTEL_TRACES_EXPORTER=otlp`` to force
        the ``http://localhost:4318/v1/traces`` default.
    sample_rate:
        Trace sampling ratio (0.0–1.0).  Default 0.1 (sample 10 %) so a
        default deployment does not flood the collector.  Overridden by the
        ``OTEL_TRACES_SAMPLE_RATIO`` env var when set, and ignored when
        ``OTEL_TRACES_SAMPLER`` / ``OTEL_TRACES_SAMPLER_ARG`` env vars are set.
    """
    if not _HAS_OTEL:
        logger.info("[Telemetry] OpenTelemetry SDK not installed — traces disabled.")
        return

    # Honor the standard OTel exporter switch.  When no collector is configured
    # (CI, local dev, tests) the OTLP exporter would retry network exports on
    # shutdown and block/starve the process, so "none" cleanly disables export.
    traces_exporter = os.environ.get("OTEL_TRACES_EXPORTER", "").strip().lower()
    if traces_exporter == "none":
        logger.info("[Telemetry] Tracing export disabled (OTEL_TRACES_EXPORTER=none).")
        return

    # Default to NO export unless a collector was explicitly configured.  A
    # hard-coded localhost:4318 fallback made every deployment without a local
    # collector spam "Connection refused" retry logs and leak export tasks.
    # An explicit endpoint (arg or standard OTel env var) opts in; setting
    # OTEL_TRACES_EXPORTER=otlp restores the local-collector default.
    configured_endpoint = (
        otlp_endpoint
        or os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
        or os.environ.get("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
    )
    if not configured_endpoint:
        if traces_exporter == "otlp":
            logger.warning(
                "[Telemetry] OTEL_TRACES_EXPORTER=otlp set but no OTLP endpoint configured — "
                "defaulting to http://localhost:4318/v1/traces."
            )
            configured_endpoint = "http://localhost:4318/v1/traces"
        else:
            logger.info("[Telemetry] Tracing export disabled (no OTEL_EXPORTER_OTLP_ENDPOINT configured).")
            return

    effective_name = os.environ.get("OTEL_SERVICE_NAME") or service_name
    endpoint = configured_endpoint
    effective_rate = _effective_sample_rate(sample_rate)

    resource = Resource.create(
        {
            "service.name": effective_name,
            "service.version": os.environ.get("APP_VERSION", "0.0.0"),
        }
    )

    provider = TracerProvider(
        resource=resource,
        sampler=ParentBasedTraceIdRatio(effective_rate),
    )

    exporter = OTLPSpanExporter(endpoint=endpoint)
    processor = BatchSpanProcessor(exporter)
    provider.add_span_processor(processor)

    otel_trace.set_tracer_provider(provider)
    logger.info(
        "[Telemetry] OTel initialised: service=%s endpoint=%s sample_rate=%.2f",
        effective_name,
        endpoint,
        effective_rate,
    )


def shutdown_telemetry() -> None:
    """Flush pending spans and shut down the global ``TracerProvider``."""
    if not _HAS_OTEL:
        return
    try:
        otel_trace.get_tracer_provider().shutdown()
        logger.info("[Telemetry] OTel shut down.")
    except Exception:
        logger.debug("[Telemetry] Shutdown error (non-fatal).", exc_info=True)
