"""
Test configuration and shared fixtures.

Architecture:
- Real PostgreSQL test DB (obs_test) — required for pgvector + asyncpg
- fakeredis for Redis — isolates tests from real Redis
- FastAPI dependency overrides for get_db and redis_client
- Lifespan patched to skip real Redis connection and APScheduler startup
- Tables created once per session; truncated between each test function
- FREE / PRO plans seeded once per session

Run with:
    cd api && pytest
    cd api && pytest tests/test_auth.py -v
"""
import asyncio
import hashlib
import os
import secrets
import uuid
from contextlib import asynccontextmanager
from typing import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, patch

import fakeredis.aioredis
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# ── Environment overrides — must happen before any app imports ────────────────
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://obs:obs@localhost:5432/obs_test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/15")
os.environ.setdefault("JWT_SECRET", "test-jwt-secret-key-for-tests-only")
os.environ.setdefault("CREDENTIAL_ENCRYPTION_KEY", "test-encrypt-key-32-chars!!!!!!!")
os.environ.setdefault("LLM_PROVIDER", "anthropic")
os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")
os.environ.setdefault("OPENAI_API_KEY", "test-key")

# Now import app modules
from app.config import settings
from app.database import Base, get_db

# Override settings for tests
settings.database_url = os.environ["DATABASE_URL"]
settings.jwt_secret = os.environ["JWT_SECRET"]
settings.credential_encryption_key = os.environ["CREDENTIAL_ENCRYPTION_KEY"]

# ── Test engine (separate from production) ────────────────────────────────────
TEST_DB_URL = settings.database_url
test_engine = create_async_engine(TEST_DB_URL, echo=False, pool_pre_ping=True)
TestSessionLocal = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)


# ── Session-scoped: create tables + seed plans ────────────────────────────────

@pytest.fixture(scope="session", autouse=True)
async def setup_database():
    """Create all tables in the test DB once per session."""
    async with test_engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        # Import all models so Base knows about them
        import app.models.org  # noqa
        import app.models.service  # noqa
        import app.models.observability  # noqa
        import app.models.invite  # noqa
        await conn.run_sync(Base.metadata.create_all)

    yield

    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await test_engine.dispose()


@pytest.fixture(scope="session", autouse=True)
async def seed_plans(setup_database):
    """Seed FREE and PRO plans — required for registration."""
    from app.models.org import Plan
    async with TestSessionLocal() as db:
        from sqlalchemy import select
        existing = await db.execute(select(Plan).where(Plan.name == "FREE"))
        if not existing.scalar_one_or_none():
            db.add(Plan(
                name="FREE",
                vertical_limit=3,
                service_limit_per_vertical=3,
                notification_retention_days=7,
                buffer_retention_hours=24,
                soft_delete_grace_days=2,
                max_pending_requests_per_vertical=20,
            ))
        existing_pro = await db.execute(select(Plan).where(Plan.name == "PRO"))
        if not existing_pro.scalar_one_or_none():
            db.add(Plan(
                name="PRO",
                vertical_limit=20,
                service_limit_per_vertical=20,
                notification_retention_days=30,
                buffer_retention_hours=72,
                soft_delete_grace_days=7,
                max_pending_requests_per_vertical=100,
            ))
        await db.commit()


# ── Function-scoped: fresh DB session + truncate between tests ────────────────

TRUNCATE_ORDER = [
    "feedback_events",
    "anomaly_events",
    "incidents",
    "deploy_events",
    "metric_windows",
    "log_entries",
    "baselines",
    "buffered_events",
    "pending_service_requests",
    "commit_reviews",
    "vertical_integrations",
    "vertical_members",
    "notification_reads",
    "notifications",
    "password_reset_tokens",
    "alert_channels",
    "org_tokens",
    "org_quotas",
    "services",
    "verticals",
    "users",
    "organizations",
    "pending_invites",
]


@pytest.fixture(autouse=True)
async def truncate_tables():
    """Truncate all data tables between each test (keeps plans intact)."""
    yield
    async with test_engine.connect() as conn:
        await conn.execute(text("SET session_replication_role = replica"))
        for tbl in TRUNCATE_ORDER:
            await conn.execute(text(f"TRUNCATE TABLE {tbl} RESTART IDENTITY CASCADE"))
        await conn.execute(text("SET session_replication_role = DEFAULT"))
        await conn.commit()


@pytest_asyncio.fixture
async def db() -> AsyncGenerator[AsyncSession, None]:
    async with TestSessionLocal() as session:
        yield session


# ── Fake Redis ─────────────────────────────────────────────────────────────────

@pytest_asyncio.fixture
async def redis_mock():
    r = fakeredis.aioredis.FakeRedis(decode_responses=False)
    yield r
    await r.aclose()


# ── FastAPI test client ────────────────────────────────────────────────────────

@pytest_asyncio.fixture
async def client(db: AsyncSession, redis_mock) -> AsyncGenerator[AsyncClient, None]:
    """
    httpx AsyncClient wired to the FastAPI app with:
    - Test DB session injected via dependency override
    - Fake Redis set on the db_module singleton
    - Lifespan startup patched to skip real Redis + scheduler
    """
    from app.main import app
    import app.database as db_module

    async def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db
    db_module.redis_client = redis_mock

    # Patch lifespan startup so it doesn't try to connect to real Redis / start scheduler
    with patch("app.main.aioredis.from_url", return_value=redis_mock), \
         patch("app.services.stream.ensure_consumer_group", new_callable=AsyncMock), \
         patch("app.main.scheduler.start"), \
         patch("app.main.scheduler.shutdown"):

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as c:
            yield c

    app.dependency_overrides.clear()
    db_module.redis_client = None


# ── User / org factory helpers ─────────────────────────────────────────────────

async def _create_user_and_org(
    db: AsyncSession,
    *,
    email: str,
    password: str = "Password123!",
    org_name: str | None = None,
    role,
    is_super_admin: bool = False,
    org_id: uuid.UUID | None = None,
) -> tuple:
    """
    Creates an Organization + User + OrgQuota + OrgToken.
    Returns (user, org, raw_token).
    """
    import bcrypt
    from sqlalchemy import select
    from app.models.org import Organization, User, OrgQuota, Plan
    from app.models.service import OrgToken
    from app.services.encryption import encrypt_key

    if org_id is None:
        org = Organization(name=org_name or f"Org-{email}")
        db.add(org)
        await db.flush()

        free_plan = (await db.execute(select(Plan).where(Plan.name == "FREE"))).scalar_one()
        quota = OrgQuota(org_id=org.id, plan_id=free_plan.id)
        db.add(quota)

        raw_token = secrets.token_urlsafe(32)
        org_token = OrgToken(
            org_id=org.id,
            token_hash=hashlib.sha256(raw_token.encode()).hexdigest(),
            token_encrypted=encrypt_key(raw_token),
            label="default",
        )
        db.add(org_token)
        org_id = org.id
    else:
        org = (await db.execute(
            __import__("sqlalchemy", fromlist=["select"]).select(Organization).where(Organization.id == org_id)
        )).scalar_one()
        raw_token = None

    pw_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    user = User(
        org_id=org_id,
        email=email,
        name=email.split("@")[0],
        password_hash=pw_hash,
        role=role,
        is_super_admin=is_super_admin,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user, org, raw_token


@pytest_asyncio.fixture
async def owner(db: AsyncSession):
    from app.models.org import UserRole
    user, org, raw_token = await _create_user_and_org(
        db, email="owner@test.com", role=UserRole.OWNER, org_name="TestOrg"
    )
    return {"user": user, "org": org, "token": raw_token}


@pytest_asyncio.fixture
async def admin(db: AsyncSession, owner):
    from app.models.org import UserRole
    user, _, _ = await _create_user_and_org(
        db, email="admin@test.com", role=UserRole.ADMIN, org_id=owner["org"].id
    )
    return {"user": user, "org": owner["org"], "token": owner["token"]}


@pytest_asyncio.fixture
async def member(db: AsyncSession, owner):
    from app.models.org import UserRole
    user, _, _ = await _create_user_and_org(
        db, email="member@test.com", role=UserRole.MEMBER, org_id=owner["org"].id
    )
    return {"user": user, "org": owner["org"]}


@pytest_asyncio.fixture
async def viewer(db: AsyncSession, owner):
    from app.models.org import UserRole
    user, _, _ = await _create_user_and_org(
        db, email="viewer@test.com", role=UserRole.VIEWER, org_id=owner["org"].id
    )
    return {"user": user, "org": owner["org"]}


@pytest_asyncio.fixture
async def super_admin(db: AsyncSession):
    from app.models.org import UserRole
    user, org, raw_token = await _create_user_and_org(
        db,
        email="superadmin@test.com",
        role=UserRole.OWNER,
        org_name="SuperAdminOrg",
        is_super_admin=True,
    )
    return {"user": user, "org": org, "token": raw_token}


# ── JWT helper ────────────────────────────────────────────────────────────────

def make_auth_headers(user) -> dict:
    """Return Authorization headers for a given User ORM object."""
    from app.middleware.auth import create_access_token
    token = create_access_token(user.id, user.org_id)
    return {"Authorization": f"Bearer {token}"}


# ── Vertical / Service factory helpers ────────────────────────────────────────

async def create_vertical(db: AsyncSession, org_id: uuid.UUID, name: str = "backend") -> object:
    from app.models.service import Vertical
    v = Vertical(org_id=org_id, name=name, description="Test vertical")
    db.add(v)
    await db.commit()
    await db.refresh(v)
    return v


async def create_service(
    db: AsyncSession,
    org_id: uuid.UUID,
    vertical_id: uuid.UUID,
    name: str = "api-service",
    sensitivity: str = "MEDIUM",
) -> tuple:
    """Returns (service, raw_ingest_token)."""
    from app.models.service import Service, ServiceSensitivity
    raw_token = secrets.token_urlsafe(32)
    svc = Service(
        org_id=org_id,
        vertical_id=vertical_id,
        name=name,
        environment="prod",
        sensitivity=ServiceSensitivity(sensitivity),
        ingest_token_hash=hashlib.sha256(raw_token.encode()).hexdigest(),
    )
    db.add(svc)
    await db.commit()
    await db.refresh(svc)
    return svc, raw_token


async def create_incident(
    db: AsyncSession,
    service_id: uuid.UUID,
    status: str = "OPEN",
    severity: str = "P3",
) -> object:
    from app.models.observability import Incident, IncidentStatus, IncidentSeverity
    inc = Incident(
        service_id=service_id,
        status=IncidentStatus(status),
        severity=IncidentSeverity(severity),
        llm_summary="Test incident summary",
        ranked_causes=[{"cause": "DB overload", "confidence": 0.9}],
    )
    db.add(inc)
    await db.commit()
    await db.refresh(inc)
    return inc


# ── OTel payload builder ──────────────────────────────────────────────────────

def build_otel_payload(
    service_name: str,
    service_namespace: str,
    sensitivity: str = "MEDIUM",
) -> dict:
    return {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        {"key": "service.name", "value": {"stringValue": service_name}},
                        {"key": "service.namespace", "value": {"stringValue": service_namespace}},
                        {"key": "service.sensitivity", "value": {"stringValue": sensitivity}},
                    ]
                },
                "scopeSpans": [],
            }
        ]
    }
