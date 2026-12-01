<div align="center">

# 🔎 ObsAI

**AI root-cause analysis for production incidents.**

ObsAI ingests OpenTelemetry traces, metrics and logs, detects anomalies against learned baselines, gathers the evidence around each incident (deploys, co-occurring signals, error spikes, similar past incidents, suspicious commits), and asks an LLM for a **ranked, evidence-cited diagnosis**. The result lands in a dashboard and in Slack.

![Python](https://img.shields.io/badge/Python-3.12-0d1117?logo=python&logoColor=00ff9c)
![FastAPI](https://img.shields.io/badge/FastAPI-0d1117?logo=fastapi&logoColor=00ff9c)
![Postgres](https://img.shields.io/badge/Postgres_+_pgvector-0d1117?logo=postgresql&logoColor=00ff9c)
![Redis](https://img.shields.io/badge/Redis-0d1117?logo=redis&logoColor=00ff9c)
![OpenTelemetry](https://img.shields.io/badge/OpenTelemetry-0d1117?logo=opentelemetry&logoColor=00ff9c)
![React](https://img.shields.io/badge/React-0d1117?logo=react&logoColor=00ff9c)
![AWS](https://img.shields.io/badge/AWS_EC2_·_ECR_·_RDS-0d1117?logo=amazonwebservices&logoColor=00ff9c)

</div>

---

## Why

On-call engineers lose most of an incident to *gathering context*: what deployed, what else is spiking, has this happened before? ObsAI does that gathering automatically, **before** the LLM is involved. The model only reasons over evidence it has been handed, and it has to cite that evidence for every cause it proposes.

## See it in action

To test it, I broke my [realtime-chat-app](https://github.com/sahil00yada/realtime-chat-app) on purpose by commenting out the user lookup in the login controller, then let ObsAI find the problem.

**The incident.** The error rate jumped to 100% (z = 99.9). ObsAI opened an incident, traced it to the exact commit and line, and suggested the fix:

<p align="center"><img src="docs/screenshots/incident-card.png" width="90%" alt="Incident with ranked root cause and fix"/></p>

**The diagnosis.** It gives a summary, causes ranked by confidence with the evidence for each, the correlated signals, and the files most likely involved:

<p align="center"><img src="docs/screenshots/incident-detail.png" width="90%" alt="Incident detail with AI summary, ranked causes and fix recommendation"/></p>

**Caught at commit time.** Separately, the commit reviewer flagged the change before it could cause trouble, here an authentication bypass:

<p align="center"><img src="docs/screenshots/commit-review-auth-bypass.png" width="90%" alt="Commit review flagging an authentication bypass"/></p>

<details>
<summary>Full commit review of an initial project push</summary>
<p align="center"><img src="docs/screenshots/commit-review-full.png" width="90%" alt="Commit review with security, performance and code-quality findings"/></p>
</details>

## How it works

```mermaid
flowchart LR
    A[Your services<br/>OTel SDK] -->|OTLP| B[OTel Collector]
    B -->|/ingest| C[FastAPI]
    C --> D[(Postgres<br/>+ pgvector)]
    C --> E[(Redis<br/>streams · cache)]
    E --> F[Detector<br/>z-score every 30s]
    F -->|anomaly| G[Correlator<br/>JIT-RAG context]
    G --> H[LLM<br/>Claude / GPT-4o]
    H --> I[Incident + RCA]
    I --> J[React dashboard]
    I --> K[Slack]
    L[GitHub] -->|commits · diffs| G
```

1. **Ingest.** An OpenTelemetry Collector forwards OTLP/JSON traces, metrics and logs to `/ingest`, authenticated with an org token. Events are buffered through Redis streams and rolled into metric windows.
2. **Detect.** Every 30 s the detector buckets recent windows and computes **z-scores** against seasonal baselines (cached in Redis, with the database as fallback). A threshold breach sustained over consecutive windows becomes an anomaly, and a service that goes silent opens a **NoData** incident.
3. **Correlate (JIT-RAG).** For each anomaly, the correlator assembles a context packet:
   - an **external-dependency short-circuit**: if a health-checked dependency is degraded, it says so and stops
   - **deploys** in the previous 2 hours
   - **co-occurring anomalies** within a 30-minute window
   - **error-log spikes**
   - the **top 5 similar past incidents** by pgvector cosine similarity
   - **commits ranked by semantic relevance** to the error, using embeddings of commit messages and diffs
4. **Diagnose.** The LLM must return strict JSON: a summary, up to 5 causes ranked by confidence (each with an `evidence` field and a runnable `fix_command`), blast radius, severity and recommended action. It is told to admit low confidence rather than guess, and it is skipped entirely when there is no signal.
5. **Learn.** Engineers confirm or dismiss incidents, and their feedback adjusts baselines through an **EMA update**. A nightly batch recomputes seasonal p50/p95/σ from 28 days of data.

### Also included
- 🛡️ **Commit reviewer**: every new commit diff is reviewed by an LLM for security, performance and code-quality issues, and the findings are graded `CRITICAL / WARNING / INFO / CLEAN`.
- 🏢 **Multi-tenant**: orgs, verticals, services, RBAC, invites and approval flows, plus a super-admin console.
- 🔐 Per-org LLM keys and secrets **encrypted at rest** (Fernet), with rotatable ingest tokens.
- 🛠️ Maintenance windows (to suppress alerts), retention and soft-delete jobs, and Slack Block Kit notifications.
- 📈 The platform instruments itself with OpenTelemetry (FastAPI, SQLAlchemy, Redis and logging).

## Tech stack

| | |
|---|---|
| **API** | FastAPI · async SQLAlchemy 2 · Alembic · Pydantic v2 · APScheduler |
| **Data** | PostgreSQL 15 + pgvector · Redis 7 (streams, baseline cache, health cache) |
| **AI** | Anthropic Claude / OpenAI GPT-4o (switchable) · `text-embedding-3-small` |
| **Telemetry** | OpenTelemetry Collector (OTLP gRPC/HTTP) · OTel Python instrumentation |
| **Frontend** | React 18 · TypeScript · Vite · Tailwind · Recharts · Zustand |
| **Infra** | Docker · GitHub Actions → ECR → EC2 · RDS · nginx |
| **Tests** | pytest suite covering auth, core engine, incidents, deploys, GitHub and dashboard |

## Project layout

```
api/
├── app/
│   ├── api/        REST routers: ingest, incidents, services, deploys, github, search…
│   ├── core/       detector · baseline · correlator · rag · llm · rca_analyzer · commit_reviewer
│   ├── services/   slack, email, github, health checker, encryption, stream consumer
│   ├── models/     SQLAlchemy models (incl. pgvector embeddings)
│   └── middleware/ JWT auth, RBAC
├── alembic/        migrations
└── tests/
frontend/           React dashboard (incidents, baselines, commit reviews, team, settings)
otel-config*.yaml   collector configs (local / prod)
scripts/            deploy, preflight and chaos-test scripts
```

## Run it locally

**Prerequisites:** Docker, Node 20+, and an Anthropic or OpenAI API key.

```bash
# 1. Configure the API
cp api/.env.example api/.env          # fill in JWT_SECRET, an LLM key, etc.

# 2. Start Postgres (pgvector), Redis and the API
docker compose up -d
docker compose exec api alembic upgrade head
# API:  http://localhost:8000   ·   docs: http://localhost:8000/docs

# 3. Start the dashboard
cd frontend && npm install && npm run dev
# UI:   http://localhost:5173
```

**Send it telemetry.** Create a service in the UI to get an ingest token, then run the collector:

```bash
export OBS_INGEST_TOKEN=<your-token>
docker run --rm -p 4317:4317 -p 4318:4318 \
  -e OBS_INGEST_TOKEN \
  -v $PWD/otel-config.yaml:/etc/otelcol-contrib/config.yaml \
  otel/opentelemetry-collector-contrib:0.111.0
```

Then point any OpenTelemetry SDK at `http://localhost:4318`. `scripts/chaos_test.sh` deliberately breaks the platform (slow queries, constraint violations, error-rate spikes, Redis flooding) so you can watch an incident and its RCA appear.

**Tests**

```bash
cd api && pip install -r requirements-test.txt && pytest
```

See [`api/tests/README.md`](api/tests/README.md) for test-database setup.

## Deployment

Pushes to `main` run [`.github/workflows/deploy.yml`](.github/workflows/deploy.yml): build the images, push them to **ECR**, then roll out on **EC2** with `docker-compose.prod.yml`. That brings up the API, nginx-served frontend and OTel collector, backed by **RDS** Postgres. `scripts/preflight.sh` validates config before each deploy.
