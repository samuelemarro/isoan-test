"""OpenTelemetry configuration utilities for TorusFlow."""

from __future__ import annotations

import logging
from typing import Any, Dict, Mapping, Optional

from opentelemetry import metrics, trace
from opentelemetry import context as otel_context
from opentelemetry.trace import get_current_span
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import (
    ConsoleMetricExporter,
    PeriodicExportingMetricReader,
)
from opentelemetry.sdk.resources import SERVICE_NAME, Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter, SimpleSpanProcessor
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

_LOGGER = logging.getLogger("torusflow.telemetry")


_CONFIGURED: bool = False
_SERVICE_NAME: str = "torusflow"
_CONSOLE_EXPORT: bool = True
_DISABLED: bool = False
_PROPAGATOR = TraceContextTextMapPropagator()


class _NoopSpan:
    def __enter__(self):
        return self
    def __exit__(self, exc_type, exc, tb):
        return False
    def set_attribute(self, *_args, **_kwargs):
        return None
    def record_exception(self, *_args, **_kwargs):
        return None


class _NoopTracer:
    def start_as_current_span(self, *_args, **_kwargs):
        return _NoopSpan()


class _NoopInstrument:
    def add(self, *_args, **_kwargs) -> None:
        return None

    def record(self, *_args, **_kwargs) -> None:
        return None


class _NoopMeter:
    def create_counter(self, *_args, **_kwargs):
        return _NoopInstrument()

    def create_histogram(self, *_args, **_kwargs):
        return _NoopInstrument()

    def create_up_down_counter(self, *_args, **_kwargs):
        return _NoopInstrument()


_NOOP_TRACER = _NoopTracer()
_NOOP_METER = _NoopMeter()


def disable_telemetry(*, reason: Optional[str] = None) -> None:
    """Disable telemetry globally and return no-op tracers/meters."""

    global _DISABLED
    if _DISABLED:
        return
    message = "Telemetry disabled; returning no-op tracer/meter."
    if reason:
        message = f"{message} Reason: {reason}"
    _LOGGER.warning(message)
    _DISABLED = True


def configure_telemetry(
    *,
    service_name: str = "torusflow",
    enable_console_exporter: bool = True,
) -> bool:
    """Configure OpenTelemetry providers using opentelemetry-distro."""

    global _CONFIGURED, _SERVICE_NAME, _CONSOLE_EXPORT

    if _DISABLED:
        return False

    if _CONFIGURED:
        if service_name != _SERVICE_NAME:
            _LOGGER.debug(
                "Telemetry already configured for '%s'; ignoring new service '%s'",
                _SERVICE_NAME,
                service_name,
            )
        return True

    resource = Resource.create({SERVICE_NAME: service_name})
    tracer_provider = TracerProvider(resource=resource)
    if enable_console_exporter:
        tracer_provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))

    try:
        trace.set_tracer_provider(tracer_provider)
    except Exception:  # pragma: no cover - defensive reuse
        _LOGGER.debug("Tracer provider already configured; keeping existing provider")

    metric_readers = []
    if enable_console_exporter:
        metric_readers.append(PeriodicExportingMetricReader(ConsoleMetricExporter()))
    meter_provider = MeterProvider(resource=resource, metric_readers=metric_readers)

    try:
        metrics.set_meter_provider(meter_provider)
    except Exception:  # pragma: no cover - defensive reuse
        _LOGGER.debug("Meter provider already configured; keeping existing provider")

    _CONFIGURED = True
    _SERVICE_NAME = service_name
    _CONSOLE_EXPORT = enable_console_exporter
    return True


def get_tracer(name: Optional[str] = None):
    """Return an OpenTelemetry tracer, configuring providers on first use."""

    if _DISABLED or trace is None:
        return _NOOP_TRACER
    configure_telemetry(service_name=_SERVICE_NAME, enable_console_exporter=_CONSOLE_EXPORT)
    return trace.get_tracer(name or _SERVICE_NAME)


def get_meter(name: Optional[str] = None):
    """Return an OpenTelemetry meter, configuring providers on first use."""

    if _DISABLED or metrics is None:
        return _NOOP_METER
    configure_telemetry(service_name=_SERVICE_NAME, enable_console_exporter=_CONSOLE_EXPORT)
    return metrics.get_meter(name or _SERVICE_NAME)


def record_event(name: str, attributes: Optional[Dict[str, Any]] = None) -> None:
    """Record a telemetry event on the active span."""

    if _DISABLED:
        return
    span = get_current_span()
    if span is None or not span.get_span_context().is_valid:
        _LOGGER.debug("Dropping event '%s' because there is no active span", name)
        return
    span.add_event(name, attributes=attributes)


def inject_trace_headers() -> Dict[str, str]:
    """Return a carrier containing the current trace context."""

    if _DISABLED:
        return {}
    carrier: Dict[str, str] = {}
    _PROPAGATOR.inject(carrier)
    return carrier


def extract_trace_context(carrier: Optional[Mapping[str, Any]]) -> otel_context.Context:
    """Extract a trace context from the provided carrier mapping."""

    if _DISABLED or not carrier:
        return otel_context.get_current()
    sanitized = {
        str(key): str(value)
        for key, value in carrier.items()
        if value is not None
    }
    return _PROPAGATOR.extract(sanitized, context=otel_context.get_current())


__all__ = [
    "configure_telemetry",
    "disable_telemetry",
    "get_meter",
    "get_tracer",
    "record_event",
    "inject_trace_headers",
    "extract_trace_context",
]
