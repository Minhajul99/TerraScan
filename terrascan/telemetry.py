"""OpenTelemetry traces and metrics (spec §14).

One trace follows a job: the API stores the trace on the job row, and the worker continues
it for every tile and for the merge. TERRASCAN_OTEL=console prints both. Off by default.
"""

import os

from opentelemetry import metrics, trace
from opentelemetry.context import Context
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import ConsoleMetricExporter, PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

from terrascan import __version__

tracer = trace.get_tracer("terrascan", __version__)
meter = metrics.get_meter("terrascan", __version__)
_propagator = TraceContextTextMapPropagator()


def setup_telemetry(service: str) -> None:
    if os.environ.get("TERRASCAN_OTEL") != "console":
        return
    resource = Resource.create({"service.name": service, "service.version": __version__})
    provider = TracerProvider(resource=resource)
    provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
    trace.set_tracer_provider(provider)
    reader = PeriodicExportingMetricReader(ConsoleMetricExporter())
    metrics.set_meter_provider(MeterProvider(resource=resource, metric_readers=[reader]))


def current_trace() -> str | None:
    """The running trace as text, to store with a job."""
    carrier: dict[str, str] = {}
    _propagator.inject(carrier)
    return carrier.get("traceparent")


def continue_trace(stored: str | None) -> Context | None:
    """The context of a stored trace, for tracer.start_as_current_span(context=...)."""
    return _propagator.extract({"traceparent": stored}) if stored else None
