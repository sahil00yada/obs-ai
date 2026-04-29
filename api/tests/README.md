# Test Suite — obs-platform API

## Prerequisites

- PostgreSQL 15 with pgvector extension running locally
- Redis running locally (or Docker)
- Test database created: `CREATE DATABASE obs_test;`

```bash
# Quick setup with Docker (if not already running)
docker-compose up -d postgres redis
docker exec -it <postgres-container> psql -U obs -c "CREATE DATABASE obs_test;"
```

## Install Test Dependencies

```bash
cd api
pip install -r requirements-test.txt
```

## Run Tests

```bash
# All tests
cd api && pytest

# Single file
cd api && pytest tests/test_auth.py -v

# With coverage
cd api && pytest --cov=app --cov-report=term-missing

# Specific test
cd api && pytest tests/test_ingest.py::test_ingest_known_service_accepted -v
```

## Test Architecture

| File | What it covers |
|------|---------------|
| `conftest.py` | DB engine, fixtures, fakeredis, user factories |
| `test_auth.py` | Register, login, forgot/reset password, JWT |
| `test_ingest.py` | OTel ingest pipeline, token auth, buffering, namespace matching |
| `test_services.py` | Vertical + service CRUD, quotas, org tokens |
| `test_incidents.py` | Incident state machine, feedback, RCA trigger |
| `test_rbac.py` | All 4 org roles + vertical membership access control |
| `test_members.py` | Vertical member add/update/remove |
| `test_notifications.py` | Notification list, read, read-all |
| `test_invite.py` | OTP invite flow, expiry, verification |
| `test_pending_requests.py` | Service approval/rejection, event replay |
| `test_super_admin.py` | Plan management, org/user admin |
| `test_dashboard.py` | Dashboard KPIs, stats, error rate |
| `test_deploy.py` | Deploy event ingestion + listing |
| `test_github.py` | GitHub integration, commit reviews |
| `test_search.py` | Semantic incident search (mocked embeddings) |
| `test_core.py` | Z-score detection, nightly baseline, EMA update, encryption |
| `test_health.py` | Health endpoint, JWT utils, stream consumer, lifecycle jobs |

## Key Design Decisions

- **Real Postgres** (not SQLite) — required for `asyncpg` + `pgvector`
- **fakeredis** — isolates Redis stream tests without a real Redis
- **Table truncation** between each test (not transactions) for reliability
- **Plans seeded once per session** — FREE and PRO rows are shared
- **All external calls mocked**: LLM (Anthropic/OpenAI), Slack, SMTP, GitHub API
- **Lifespan patched** — APScheduler and real Redis connection skipped in tests
