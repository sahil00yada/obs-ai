# Observability Platform

Full-stack AI-powered observability SaaS. Detects anomalies per integration/tenant, correlates with GitHub commits, applies JIT semantic RAG filtering, reasons with Claude or GPT-4o, delivers root cause analysis to a React dashboard and Slack. Includes automated commit security review on every push.

```
obs-platform/
├── backend/     — Node.js / TypeScript API, detection engine, AI forensics
└── frontend/    — React + Recharts dashboard (multi-tenant aware)
```

---

## Quick Start — 3 terminals, ~10 minutes

### Prerequisites
- Docker + Docker Compose
- Node.js 20+
- Anthropic **or** OpenAI API key
- GitHub token → https://github.com/settings/tokens (repo read scope)

---

### Terminal 1 — Infrastructure (Postgres + Redis)

```bash
cd backend
docker compose up
```

---

### Terminal 2 — Backend API + Detection engine

```bash
cd backend
cp .env.example .env
# Fill in required variables (see Environment Variables section below)
npm install
npm run dev
```

You should see:
```
[Server]  http://localhost:3000
[Queue]   Persistent background worker running
[Detector] Running every 30s
[Commit Reviewer] Polling <owner>/<repo> every 10m
```

---

### Terminal 3 — Frontend

```bash
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173**

---

### Onboard your first integration

```bash
# 1. Register an organization
curl -X POST http://localhost:3000/api/auth/register \
  -H "Content-Type: application/json" \
  -d '{"orgName": "Acme Corp", "email": "admin@acme.com", "password": "secret"}'
# → returns { token, data: { org, user } }

# 2. Create an integration (gets an ingest API key)
curl -X POST http://localhost:3000/api/integrations \
  -H "Authorization: Bearer <JWT_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{"name": "payment-service", "type": "CUSTOM_APP"}'
# → returns { data: { config: { ingest_api_key: "obs_..." } } }

# 3. Send logs from your service
curl -X POST http://localhost:3000/ingest \
  -H "x-api-key: obs_..." \
  -H "Content-Type: application/json" \
  -d '{"level": "error", "message": "Connection pool exhausted after 30000ms"}'
```

---

### Trigger an incident (simulation)

Option A — scripted simulation (fastest):
```bash
cd backend
npm run simulate
```

Option B — live sample service you can break and fix:
```bash
cd backend
npm run sample-service

# In a 5th terminal:
curl -X POST http://localhost:3001/break \
  -H "Content-Type: application/json" \
  -d '{"reason": "N+1 query missing index on products.sku"}'

# After seeing the incident in the dashboard:
curl -X POST http://localhost:3001/fix
```

---

## What you'll see

Within 30–60 seconds of triggering an incident:

1. **Backend terminal** — colored incident report with signal, deploy, slow query logs, and ranked root causes
2. **Frontend dashboard** (`http://localhost:5173`) — live service health table, incident cards with expandable root cause analysis, confidence bars, fix commands, PR review page
3. **Slack** — rich Block Kit message (if `SLACK_WEBHOOK_URL` is set)

---

## Architecture

```
Your App → POST /ingest (Bearer obs_...)
                │
          Redis Stream (obs:logs:stream)
                │
      Stream Consumer (batch → Prisma → Postgres)
                │
      Detection Engine (every 30s, per integration)
      Z-Score vs rolling baseline
                │ anomaly
      Correlation Engine
      GitHub commits + ORM slow query logs
                │ context packet
      JIT RAG Engine (OpenAI embeddings → cosine similarity)
      Prunes commits down to top-3 most semantically relevant
                │
      Claude / GPT-4o → ranked root causes (JSON)
                │
      Terminal report + React dashboard + Slack

GitHub Polling (every 10m)
      → Commit Review Engine (security + perf analysis)
      → Stored in Postgres → surfaced on PR Reviews page
```

### Multi-tenant isolation

Every log, anomaly, deploy event, and incident is scoped to `orgId` + `integrationId` in Postgres. JWT tokens carry `orgId` so the frontend only ever reads its own tenant's data. The ingest endpoint authenticates via a per-integration `ingest_api_key` (no JWT needed for push paths).

### No direct DB access needed

The platform reads DB intelligence from application logs:
- ORM slow query logs (Prisma: `+45231ms`, TypeORM: `[SLOW QUERY: 38000ms]`)
- Connection pool exhaustion errors logged by the app
- DB timeout messages from service logs

---

## Backend API

### Auth

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| POST | `/api/auth/register` | — | Create org + admin user, returns JWT |
| POST | `/api/auth/login` | — | Authenticate, returns JWT |

### Integrations (JWT required)

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| POST | `/api/integrations` | JWT | Create integration, auto-generates `ingest_api_key` |
| GET | `/api/integrations` | JWT | List org integrations |

### Telemetry Ingestion (ingest key required)

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| POST | `/ingest` | `x-api-key` or `Bearer` | Send log entries (single or batch array) |
| POST | `/deploy` | `Bearer` | Record a deployment event |

### Dashboard & Incidents (org-scoped)

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/stats?orgId=` | Service health stats + recent incidents |
| GET | `/incidents?orgId=` | List incidents (paginated) |
| GET | `/incidents/:id` | Single incident detail |
| PATCH | `/incidents/:id` | Update status (resolved / false_positive) |
| GET | `/health` | Health check |

### Commit Reviews

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/commit-reviews` | List reviews (filter by `?severity=`) |
| GET | `/api/commit-reviews/:sha` | Single commit review |
| POST | `/api/commit-reviews/poll` | Manually trigger a GitHub scan |
| POST | `/api/commit-reviews/:sha/re-review` | Force re-review a commit |
| GET | `/api/commit-stats` | Aggregate review severity counts |

---

## Environment Variables

### Backend `.env`

| Variable | Required | Description |
|----------|----------|-------------|
| `ANTHROPIC_API_KEY` | LLM* | Claude API key (console.anthropic.com) |
| `OPENAI_API_KEY` | LLM* | OpenAI API key — also used for RAG embeddings |
| `LLM_PROVIDER` | No | `openai` (default) or `anthropic` |
| `GITHUB_TOKEN` | No | GitHub PAT (repo read scope) — enables commit review |
| `GITHUB_REPO_OWNER` | No | GitHub username/org |
| `GITHUB_REPO_NAME` | No | Repository name |
| `GITHUB_REVIEW_BRANCH` | No | Branch to poll (default: `main`) |
| `DATABASE_URL` | Yes | PostgreSQL connection string |
| `REDIS_URL` | Yes | Redis connection string |
| `JWT_SECRET` | Yes | Secret for signing JWTs (use a strong random value in prod) |
| `SUPER_ADMIN_SECRET` | No | Secret to grant `isSuperAdmin` on registration |
| `SLACK_WEBHOOK_URL` | No | Slack incoming webhook URL |
| `DETECTION_INTERVAL_SECONDS` | No | Default: `30` |
| `ANOMALY_THRESHOLD` | No | Z-score threshold, default: `3.0` |
| `PORT` | No | Default: `3000` |
| `FRONTEND_URL` | No | CORS origin, default: `http://localhost:5173` |
| `STREAM_BATCH_SIZE` | No | Redis stream consumer batch size, default: `500` |

> *At least one of `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` is required. `OPENAI_API_KEY` is also required for the JIT RAG embedding engine regardless of chosen LLM provider.

---

## AI Engine Details

| Component | Description |
|-----------|-------------|
| **Anomaly Detector** | Z-score over rolling 30s windows vs 12-period baseline. Fast-track override at ≥50% error rate. |
| **JIT RAG Engine** | When >3 commits exist, embeds all via `text-embedding-3-small` and filters down to top-3 most semantically relevant to the incident error logs. Prevents LLM context overflow. |
| **LLM Analysis** | `claude-sonnet-4-20250514` or `gpt-4o`. Strict JSON schema response with ranked root causes + evidence quoting exact diff lines. |
| **Commit Reviewer** | Polls configured branch every 10 minutes, reviews each new commit for security issues, performance problems, suspicious patterns, and code quality. Supports `critical / warning / info / clean` severity. |
| **MongoDB Profiler** | Optional background monitor for MongoDB connection metrics and slow operations, streaming them into the log pipeline. |

---

## What's planned (Phase 2+)

- Kafka for high-throughput ingestion
- ClickHouse for time-series at scale
- Seasonal baselines (per hour-of-day, day-of-week)
- pgvector for cross-incident similarity search
- Automated remediation (rollback triggering)
- Prometheus exporter integration
