import logging
import time
from typing import TYPE_CHECKING

from .config import settings

if TYPE_CHECKING:
    from fastapi import FastAPI

logger = logging.getLogger(__name__)


def setup_telemetry(app: "FastAPI") -> None:
    if not settings.otel_exporter_endpoint:
        return

    from opentelemetry import trace, metrics
    from opentelemetry.sdk.resources import Resource, SERVICE_NAME
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
    from opentelemetry.sdk._logs import LoggerProvider
    from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
    from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
    from opentelemetry._logs import set_logger_provider
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
    from opentelemetry.instrumentation.redis import RedisInstrumentor
    from opentelemetry.instrumentation.logging import LoggingInstrumentor

    resource = Resource(attributes={
        SERVICE_NAME: settings.otel_service_name,
        "service.namespace": settings.otel_service_namespace,
        "service.sensitivity": settings.otel_service_sensitivity,
    })

    endpoint = settings.otel_exporter_endpoint.rstrip("/")

    # Traces
    tracer_provider = TracerProvider(resource=resource)
    tracer_provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint}/v1/traces"))
    )
    trace.set_tracer_provider(tracer_provider)

    # Metrics
    metric_reader = PeriodicExportingMetricReader(
        OTLPMetricExporter(endpoint=f"{endpoint}/v1/metrics"),
        export_interval_millis=60_000,
    )
    meter_provider = MeterProvider(resource=resource, metric_readers=[metric_reader])
    metrics.set_meter_provider(meter_provider)

    # Logs
    log_provider = LoggerProvider(resource=resource)
    log_provider.add_log_record_processor(
        BatchLogRecordProcessor(OTLPLogExporter(endpoint=f"{endpoint}/v1/logs"))
    )
    set_logger_provider(log_provider)

    # Auto-instrumentation
    excluded = "/ingest,/health"
    FastAPIInstrumentor.instrument_app(app, excluded_urls=excluded)
    SQLAlchemyInstrumentor().instrument()
    RedisInstrumentor().instrument()
    LoggingInstrumentor().instrument(set_logging_format=True)

    _register_slow_query_listener()

    logger.info(
        "OTel self-instrumentation enabled → %s (service=%s namespace=%s)",
        endpoint,
        settings.otel_service_name,
        settings.otel_service_namespace,
    )


def _register_slow_query_listener() -> None:
    """Emit a WARNING log for any SQL query that exceeds slow_query_threshold_ms."""
    try:
        from sqlalchemy import event
        from sqlalchemy.engine import Engine
    except ImportError:
        return

    threshold_s = settings.slow_query_threshold_ms / 1000.0
    slow_log = logging.getLogger("obs.slow_query")

    @event.listens_for(Engine, "before_cursor_execute")
    def _before(conn, cursor, statement, parameters, context, executemany):
        conn.info.setdefault("_query_start", time.perf_counter())

    @event.listens_for(Engine, "after_cursor_execute")
    def _after(conn, cursor, statement, parameters, context, executemany):
        elapsed = time.perf_counter() - conn.info.pop("_query_start", time.perf_counter())
        if elapsed >= threshold_s:
            slow_log.warning(
                "Slow query (%.0f ms): %s",
                elapsed * 1000,
                statement[:500],
                extra={"duration_ms": round(elapsed * 1000), "sql": statement[:500]},
            )
