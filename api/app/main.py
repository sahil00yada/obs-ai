"""
Intelligent Observability Platform — FastAPI entry point.

Startup sequence:
  1. Connect to Redis (singleton)
  2. Ensure Redis consumer group exists
  3. Start APScheduler:
     - Every 5s  : Redis stream consumer → Postgres
     - Every 30s : Anomaly detection cycle
     - Every 60s : External dependency health checks
     - Every 10m : GitHub commit reviewer
     - Daily 00:30 UTC: Nightly baseline batch
  4. Mount all routers
"""
import logging
from contextlib import asynccontextmanager

import redis.asyncio as aioredis
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
import app.database as db_module

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s — %(message)s")
logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler(timezone="UTC")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── Startup ──────────────────────────────────────────────────
    logger.info("Connecting to Redis…")
    db_module.redis_client = aioredis.from_url(settings.redis_url, decode_responses=False)
    await db_module.redis_client.ping()
    logger.info("Redis connected")

    from app.services.stream import ensure_consumer_group
    await ensure_consumer_group()

    # Schedule background jobs
    from app.services.stream import run_stream_consumer
    from app.core.detector import run_detection_cycle
    from app.services.health_checker import run_health_checks
    from app.core.baseline import run_nightly_baseline_batch
    from app.database import AsyncSessionLocal

    async def _traced_stream_consumer():
        from app.telemetry import job_span
        with job_span("stream_consumer"):
            await run_stream_consumer()

    async def _traced_detection_cycle():
        from app.telemetry import job_span
        with job_span("detection_cycle"):
            await run_detection_cycle()

    async def _traced_health_checks():
        from app.telemetry import job_span
        with job_span("health_checker"):
            await run_health_checks()

    scheduler.add_job(_traced_stream_consumer, "interval", seconds=5, id="stream_consumer", max_instances=1)
    scheduler.add_job(_traced_detection_cycle, "interval", seconds=settings.detection_interval_seconds, id="detector", max_instances=1)
    scheduler.add_job(_traced_health_checks, "interval", seconds=60, id="health_checker", max_instances=1)
    scheduler.add_job(_run_github_poller, "interval", minutes=10, id="github_poller", max_instances=1)
    scheduler.add_job(
        _run_baseline_batch,
        CronTrigger(hour=0, minute=30, timezone="UTC"),
        id="baseline_batch",
        max_instances=1,
    )
    scheduler.add_job(_run_check_soft_deletes, "interval", hours=1, id="check_soft_deletes", max_instances=1)
    scheduler.add_job(_run_warn_soft_deletes, "interval", hours=1, id="warn_soft_deletes", max_instances=1)
    scheduler.add_job(_run_check_buffer_expiry, "interval", minutes=15, id="check_buffer_expiry", max_instances=1)
    scheduler.add_job(
        _run_clean_notifications,
        CronTrigger(hour=1, minute=0, timezone="UTC"),
        id="clean_notifications",
        max_instances=1,
    )
    scheduler.add_job(
        _run_retention_cleanup,
        CronTrigger(hour=3, minute=0, timezone="UTC"),
        id="retention_cleaner",
        max_instances=1,
    )
    scheduler.start()
    logger.info("Scheduler started — all background jobs active")

    yield

    # ── Shutdown ─────────────────────────────────────────────────
    scheduler.shutdown(wait=False)
    if db_module.redis_client:
        await db_module.redis_client.close()
    await db_module.engine.dispose()
    logger.info("Shutdown complete")


async def _run_github_poller():
    from app.services.github import run_github_poller
    from app.telemetry import job_span
    with job_span("github_poller"):
        await run_github_poller()


async def _run_baseline_batch():
    from app.core.baseline import run_nightly_baseline_batch
    from app.database import AsyncSessionLocal
    from app.telemetry import job_span
    with job_span("baseline_batch"):
        async with AsyncSessionLocal() as db:
            await run_nightly_baseline_batch(db)


async def _run_check_soft_deletes():
    from app.database import AsyncSessionLocal
    from app.jobs.lifecycle import check_soft_deletes
    from app.telemetry import job_span
    with job_span("check_soft_deletes"):
        async with AsyncSessionLocal() as db:
            await check_soft_deletes(db)


async def _run_warn_soft_deletes():
    from app.database import AsyncSessionLocal
    from app.jobs.lifecycle import warn_soft_deletes
    from app.telemetry import job_span
    with job_span("warn_soft_deletes"):
        async with AsyncSessionLocal() as db:
            await warn_soft_deletes(db)


async def _run_check_buffer_expiry():
    from app.database import AsyncSessionLocal
    from app.jobs.lifecycle import check_buffer_expiry
    from app.telemetry import job_span
    with job_span("check_buffer_expiry"):
        async with AsyncSessionLocal() as db:
            await check_buffer_expiry(db)


async def _run_clean_notifications():
    from app.database import AsyncSessionLocal
    from app.jobs.lifecycle import clean_notifications
    from app.telemetry import job_span
    with job_span("clean_notifications"):
        async with AsyncSessionLocal() as db:
            await clean_notifications(db)


async def _run_retention_cleanup():
    from app.core.retention import run_retention_cleanup
    from app.telemetry import job_span
    with job_span("retention_cleanup"):
        await run_retention_cleanup()


# ── App ──────────────────────────────────────────────────────────────────────

app = FastAPI(
    title="Intelligent Observability Platform",
    version="1.0.0",
    description="AI-native observability backend with anomaly detection, correlation, and LLM root cause analysis.",
    lifespan=lifespan,
)

from app.telemetry import setup_telemetry
setup_telemetry(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origin.split(",")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routers ──────────────────────────────────────────────────────────────────

from app.api.auth import router as auth_router
from app.api.services import router as services_router
from app.api.incidents import router as incidents_router
from app.api.ingest import router as ingest_router
from app.api.deploy import router as deploy_router
from app.api.search import router as search_router
from app.api.dashboard import router as dashboard_router
from app.api.github import router as github_router
from app.api.notifications import router as notifications_router
from app.api.pending_requests import router as pending_requests_router
from app.api.members import router as members_router
from app.api.super_admin import router as super_admin_router
from app.api.invite import router as invite_router
from app.api.maintenance import router as maintenance_router

app.include_router(auth_router)
app.include_router(services_router)
app.include_router(incidents_router)
app.include_router(ingest_router)
app.include_router(deploy_router)
app.include_router(search_router)
app.include_router(dashboard_router)
app.include_router(github_router)
app.include_router(notifications_router)
app.include_router(pending_requests_router)
app.include_router(members_router)
app.include_router(super_admin_router)
app.include_router(invite_router)
app.include_router(maintenance_router)


@app.get("/health")
async def health():
    return {"status": "ok", "version": "1.0.0"}
