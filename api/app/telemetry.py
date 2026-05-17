import logging
import time
from contextlib import contextmanager
from typing import TYPE_CHECKING, Optional

from .config import settings

if TYPE_CHECKING:
    from fastapi import FastAPI

logger = logging.getLogger(__name__)

# Non-global tracer provider for background jobs (obs-worker)
_worker_tracer: Optional[object] = None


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

    endpoint = settings.otel_exporter_endpoint.rstrip("/")

    def _make_exporter_kwargs():
        return dict(endpoint=f"{endpoint}/v1/traces")

    def _resource(service_name: str) -> Resource:
        return Resource(attributes={
            SERVICE_NAME: service_name,
            "service.namespace": settings.otel_service_namespace,
            "service.sensitivity": settings.otel_service_sensitivity,
        })

    # ── obs-api: HTTP layer (global provider) ─────────────────────
    api_resource = _resource("obs-api")
    tracer_provider = TracerProvider(resource=api_resource)
    tracer_provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint}/v1/traces"))
    )
    trace.set_tracer_provider(tracer_provider)

    metric_reader = PeriodicExportingMetricReader(
        OTLPMetricExporter(endpoint=f"{endpoint}/v1/metrics"),
        export_interval_millis=60_000,
    )
    meter_provider = MeterProvider(resource=api_resource, metric_readers=[metric_reader])
    metrics.set_meter_provider(meter_provider)

    log_provider = LoggerProvider(resource=api_resource)
    log_provider.add_log_record_processor(
        BatchLogRecordProcessor(OTLPLogExporter(endpoint=f"{endpoint}/v1/logs"))
    )
    set_logger_provider(log_provider)

    # ── obs-worker: background jobs (non-global provider) ─────────
    global _worker_tracer
    worker_resource = _resource("obs-worker")
    worker_provider = TracerProvider(resource=worker_resource)
    worker_provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint}/v1/traces"))
    )
    _worker_tracer = worker_provider.get_tracer("obs.worker")

    # ── Auto-instrumentation ───────────────────────────────────────
    FastAPIInstrumentor.instrument_app(app, excluded_urls="/ingest,/health")
    SQLAlchemyInstrumentor().instrument()
    RedisInstrumentor().instrument()
    LoggingInstrumentor().instrument(set_logging_format=True)

    _register_slow_query_listener()

    logger.info(
        "OTel self-instrumentation enabled → %s  services: obs-api, obs-worker, obs-db, obs-redis",
        endpoint,
    )


@contextmanager
def job_span(job_name: str):
    """
    Wraps a background job in an obs-worker span.
    No-op if OTel is not configured.

    Usage:
        with job_span("run_detection_cycle"):
            await run_detection_cycle()
    """
    if _worker_tracer is None:
        yield
        return

    with _worker_tracer.start_as_current_span(job_name) as span:
        try:
            yield span
        except Exception as exc:
            from opentelemetry.trace import StatusCode
            span.set_status(StatusCode.ERROR, str(exc))
            span.record_exception(exc)
            raise


def _register_slow_query_listener() -> None:
    """Emit a WARNING log for any SQL query that exceeds slow_query_threshold_ms."""
    try:
        from sqlalchemy import event
        from app.database import engine as async_engine
    except ImportError:
        return

    sync_engine = async_engine.sync_engine
    threshold_s = settings.slow_query_threshold_ms / 1000.0
    slow_log = logging.getLogger("obs.slow_query")

    # Register on the sync_engine instance — cursor-level events fire here
    # even when the outer call is async (asyncpg shim routes through this layer).
    @event.listens_for(sync_engine, "before_cursor_execute")
    def _before(conn, cursor, statement, parameters, context, executemany):
        conn.info.setdefault("_query_start", time.perf_counter())

    @event.listens_for(sync_engine, "after_cursor_execute")
    def _after(conn, cursor, statement, parameters, context, executemany):
        elapsed = time.perf_counter() - conn.info.pop("_query_start", time.perf_counter())
        if elapsed >= threshold_s:
            slow_log.warning(
                "Slow query (%.0f ms): %s",
                elapsed * 1000,
                statement[:500],
                extra={"duration_ms": round(elapsed * 1000), "sql": statement[:500]},
            )
