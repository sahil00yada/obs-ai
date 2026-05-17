#!/bin/bash
# chaos_test.sh — Deliberately break obs-platform to test RCA detection.
#
# What this does (in order):
#   1. Slow DB queries  → triggers slow_query WARNING logs via OTel
#   2. DB constraint violations → generates ERROR logs with stack traces
#   3. Malformed ingest payloads → 422 error spans on obs-api
#   4. Concurrent bad API requests → spikes error rate above Z-score threshold
#   5. Redis key flooding → obs-redis anomaly signal
#   6. Waits for anomaly detector (runs every 30s) then shows open incidents
#
# Run on EC2:  bash scripts/chaos_test.sh
# Optional:   bash scripts/chaos_test.sh --token <your-api-jwt-token>

set -euo pipefail

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m'

API_URL="http://localhost:8000"
API_CONTAINER="obs-api"
REDIS_CONTAINER="obs-redis"
TOKEN=""

# Parse --token flag
while [[ $# -gt 0 ]]; do
  case $1 in
    --token) TOKEN="$2"; shift 2 ;;
    *) shift ;;
  esac
done

step()  { echo -e "\n${CYAN}${BOLD}[$1]${NC} $2"; }
pass()  { echo -e "  ${GREEN}✓${NC} $1"; }
warn()  { echo -e "  ${YELLOW}!${NC} $1"; }
fire()  { echo -e "  ${RED}💥${NC} $1"; }

echo ""
echo -e "${BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${BOLD}  obs-platform chaos test${NC}"
echo -e "${BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"

# ── Preflight ──────────────────────────────────────────────────────────────────
step "0" "Checking containers are running"
for c in "$API_CONTAINER" "$REDIS_CONTAINER"; do
  if docker ps --format '{{.Names}}' | grep -q "^$c$"; then
    pass "$c is running"
  else
    echo -e "  ${RED}✗${NC} $c is not running — aborting"
    exit 1
  fi
done

# ── Phase 1: Slow DB queries ───────────────────────────────────────────────────
step "1" "Slow DB queries (each ~1.2s — triggers slow_query WARNING logs)"
fire "Running 6 × pg_sleep(1.2) through the app's own DB session..."
docker exec "$API_CONTAINER" python3 - <<'PYEOF'
import asyncio, logging
from app.database import AsyncSessionLocal
from sqlalchemy import text

logging.basicConfig(level=logging.WARNING)

async def run():
    async with AsyncSessionLocal() as db:
        for i in range(6):
            await db.execute(text("SELECT pg_sleep(1.2)"))
            print(f"  slow query {i+1}/6 done")

asyncio.run(run())
PYEOF
pass "Slow queries complete — expect 'Slow query (1200 ms)' WARNING logs in obs-api"

# ── Phase 2: DB errors (constraint violations + bad queries) ───────────────────
step "2" "DB errors — constraint violations and type errors"
fire "Inserting duplicate primary keys and invalid types to generate ERROR logs..."
docker exec "$API_CONTAINER" python3 - <<'PYEOF'
import asyncio, logging
from app.database import AsyncSessionLocal
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

log = logging.getLogger("chaos.db")
logging.basicConfig(level=logging.ERROR, format="%(asctime)s %(levelname)s %(name)s — %(message)s")

async def run():
    errors = 0
    async with AsyncSessionLocal() as db:
        # Bad type cast — guaranteed to raise
        bad_queries = [
            "SELECT * FROM services WHERE id = 'not-a-uuid'::uuid",
            "SELECT * FROM metric_windows WHERE window_start = 'not-a-timestamp'::timestamptz",
            "INSERT INTO services (id, name) VALUES ('00000000-0000-0000-0000-000000000000', 'chaos') ON CONFLICT DO NOTHING",
            "SELECT * FROM incidents WHERE id = 'ffffffff-ffff-ffff-ffff-ffffffffffff'::uuid AND 1/0 = 1",
        ]
        for q in bad_queries:
            try:
                await db.execute(text(q))
                await db.commit()
            except Exception as e:
                await db.rollback()
                log.error("DB error during chaos test: %s — query: %s", str(e)[:200], q[:80])
                errors += 1

    print(f"  Generated {errors} DB error log entries")

asyncio.run(run())
PYEOF
pass "DB error logs generated"

# ── Phase 3: Malformed ingest payloads ────────────────────────────────────────
step "3" "Malformed /ingest payloads — 422 error spans on obs-api"
fire "Sending 40 malformed OTLP payloads..."
INGEST_TOKEN=""
if [ -f /home/ec2-user/obs.env ]; then
  INGEST_TOKEN=$(awk -F= '/^OBS_INGEST_TOKEN=/{print $2}' /home/ec2-user/obs.env)
fi

# Run HTTP phases inside the obs-api container where curl/python are available
docker exec "$API_CONTAINER" python3 - <<PYEOF
import urllib.request, urllib.error, json, threading, time

API = "http://localhost:8000"
TOKEN = """$INGEST_TOKEN"""

def post(path, body, headers={}):
    try:
        data = body.encode() if isinstance(body, str) else body
        req = urllib.request.Request(f"{API}{path}", data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        if TOKEN:
            req.add_header("Authorization", f"Bearer {TOKEN}")
        for k, v in headers.items():
            req.add_header(k, v)
        urllib.request.urlopen(req, timeout=5)
    except Exception:
        pass

payloads = [
    '{"resourceSpans": "not-an-array"}',
    '{"resourceSpans": [{"resource": null, "scopeSpans": []}]}',
    'not valid json at all %%%',
    '{"resourceSpans": [{"resource": {"attributes": []}, "scopeSpans": [{"spans": [{"traceId": "bad", "spanId": "bad", "name": "", "startTimeUnixNano": "0", "endTimeUnixNano": "0", "status": {"code": 2}}]}]}]}',
    '{}',
]

threads = [threading.Thread(target=post, args=("/ingest", payloads[i % 5])) for i in range(40)]
for t in threads: t.start()
for t in threads: t.join()
print("  40 malformed ingest requests complete")
PYEOF
pass "40 malformed ingest requests sent"

# ── Phase 4: Auth error flood ─────────────────────────────────────────────────
step "4" "Auth error flood — 401s across multiple routes"
fire "Sending 60 requests with invalid/expired tokens..."
docker exec "$API_CONTAINER" python3 - <<'PYEOF'
import urllib.request, urllib.error, threading

API = "http://localhost:8000"
BAD_TOKEN = "Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJjaGFvcyJ9.invalid_signature"
ROUTES = [
    ("GET",  "/v1/services"),
    ("GET",  "/v1/incidents"),
    ("GET",  "/v1/verticals"),
    ("GET",  "/api/stats"),
    ("GET",  "/v1/incidents/00000000-0000-0000-0000-000000000001"),
]

def hit(method, path):
    try:
        req = urllib.request.Request(f"{API}{path}", method=method)
        req.add_header("Authorization", BAD_TOKEN)
        urllib.request.urlopen(req, timeout=5)
    except Exception:
        pass

threads = [threading.Thread(target=hit, args=(ROUTES[i % len(ROUTES)][0], ROUTES[i % len(ROUTES)][1])) for i in range(60)]
for t in threads: t.start()
for t in threads: t.join()
print("  60 bad-auth requests complete")
PYEOF
pass "Auth flood complete"

# ── Phase 5: Redis flooding ───────────────────────────────────────────────────
step "5" "Redis — flood ephemeral keys to generate memory pressure signal"
fire "Writing 500 large keys to obs-redis..."
docker exec "$REDIS_CONTAINER" redis-cli eval "
  for i=1,500 do
    redis.call('SET', 'chaos:key:' .. i, string.rep('x', 1024), 'EX', 60)
  end
  return 'ok'
" 0 > /dev/null
pass "500 × 1KB keys written to Redis (TTL 60s — auto-expire)"

# ── Phase 6: Direct ERROR log injection ───────────────────────────────────────
step "6" "Injecting structured ERROR logs directly into obs-api OTel pipeline"
fire "Writing realistic error scenarios to Python logger..."
docker exec "$API_CONTAINER" python3 - <<'PYEOF'
import logging, time

# These loggers are instrumented by LoggingInstrumentor — they flow to OTel
scenarios = [
    ("app.services.stream",   "ERROR",    "Stream consumer failed to process batch: Connection reset by peer after 3 retries"),
    ("app.core.detector",     "ERROR",    "Anomaly detection cycle crashed: division by zero in z-score calculation — metric_window id=chaos-test"),
    ("app.core.rca_analyzer", "ERROR",    "LLM call timed out after 30s — incident rca pending for service obs-api"),
    ("app.api.ingest",        "WARNING",  "Ingest rejected 12 spans: missing required attribute service.name — dropping batch"),
    ("app.services.stream",   "WARNING",  "Redis stream consumer lag exceeded 500 messages — processing falling behind"),
    ("app.core.baseline",     "ERROR",    "Nightly baseline batch failed: could not acquire DB lock after 60s — skipping window"),
    ("obs.slow_query",        "WARNING",  "Slow query (2340 ms): SELECT * FROM metric_windows WHERE service_id = $1 ORDER BY window_start DESC"),
    ("app.api.ingest",        "ERROR",    "Unhandled exception in ingest pipeline: KeyError 'scopeSpans' — raw payload dropped"),
    ("app.core.detector",     "WARNING",  "Detection cycle skipped: baseline not yet established for service obs-worker (< 3 windows)"),
    ("app.services.github",   "ERROR",    "GitHub API rate limited (429) — commit review backlog growing, last processed sha=a3e3aedc"),
]

for logger_name, level, message in scenarios:
    log = logging.getLogger(logger_name)
    getattr(log, level.lower())(message)
    time.sleep(0.05)

print(f"  Injected {len(scenarios)} structured log entries across {len(set(s[0] for s in scenarios))} loggers")
PYEOF
pass "Structured error/warning logs injected"

# ── Phase 7: Concurrent spike — push error rate above Z-score threshold ────────
step "7" "Final error rate spike — 500 error spans in 5 waves to push Z-score > 2.0"
fire "Writing flood script and copying into container..."
cat > /tmp/_chaos_flood.py << 'PYEOF'
import json, threading, uuid, time, os, urllib.request

TOKEN = os.environ.get("INGEST_TOKEN", "")

def send_error(i):
    payload = json.dumps({"resourceSpans": [{"resource": {"attributes": [
        {"key": "service.name",        "value": {"stringValue": "obs-api"}},
        {"key": "service.namespace",   "value": {"stringValue": "platform"}},
        {"key": "service.sensitivity", "value": {"stringValue": "MEDIUM"}},
    ]}, "scopeSpans": [{"spans": [{"traceId": uuid.uuid4().hex + uuid.uuid4().hex,
        "spanId": uuid.uuid4().hex[:16], "name": f"chaos.error.{i}",
        "startTimeUnixNano": "1000000000000", "endTimeUnixNano": "2000000000000",
        "status": {"code": 2, "message": f"deliberate chaos error {i}"}}]}]}]})
    try:
        req = urllib.request.Request("http://localhost:8000/ingest", data=payload.encode(), method="POST")
        req.add_header("Content-Type", "application/json")
        if TOKEN: req.add_header("Authorization", f"Bearer {TOKEN}")
        urllib.request.urlopen(req, timeout=3)
    except: pass

for wave in range(5):
    threads = [threading.Thread(target=send_error, args=(wave*100+i,)) for i in range(100)]
    for t in threads: t.start()
    for t in threads: t.join()
    print(f"  wave {wave+1}/5 complete (100 error spans)")
    time.sleep(2)
PYEOF
docker cp /tmp/_chaos_flood.py "$API_CONTAINER":/tmp/_chaos_flood.py
docker exec -e INGEST_TOKEN="$INGEST_TOKEN" "$API_CONTAINER" python3 /tmp/_chaos_flood.py
pass "500-span error flood complete"

# ── Summary ───────────────────────────────────────────────────────────────────
echo ""
echo -e "${BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${BOLD}  Chaos injection complete. What to expect:${NC}"
echo -e "${BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo ""
echo -e "  ${CYAN}Signals injected:${NC}"
echo "    • 6 slow DB queries (1200ms each) → slow_query WARNING logs"
echo "    • 4 DB constraint/type errors     → ERROR logs with query detail"
echo "    • 40 malformed ingest payloads    → 422 error spans on obs-api"
echo "    • 60 bad-auth requests            → 401 error spans"
echo "    • 500 Redis keys                  → memory pressure on obs-redis"
echo "    • 10 structured log entries       → ERROR/WARNING across 6 loggers"
echo "    • 80 concurrent error spans       → Z-score spike on obs-api"
echo ""
echo -e "  ${YELLOW}Wait ~30–60s for the anomaly detector to run, then:${NC}"
echo ""
echo "    1. Open the Incidents page — you should see a new P1/P2 on obs-api"
echo "    2. The RCA should cite: slow queries, ingest errors, and the log entries"
echo "    3. 'Recent risky commit' should be 'none' (no high-risk commits)"
echo ""
echo -e "  ${CYAN}Live log tailing while you wait:${NC}"
echo "    docker logs obs-api -f --since=2m 2>&1 | grep -E 'ERROR|WARNING|slow query'"
echo ""

# ── Optional: tail logs automatically ──────────────────────────────────────────
echo -e "${BOLD}Tailing obs-api logs for the next 45s (Ctrl+C to stop early)...${NC}"
echo ""
docker logs obs-api --since=10s 2>&1 | grep -E "slow query|ERROR|WARNING|chaos|anomaly|incident" || true
echo "(waiting 35s for anomaly detector cycle...)"
sleep 35
docker logs obs-api --since=45s 2>&1 | grep -E "slow query|ERROR|WARNING|chaos|anomaly|incident" || true

echo ""
echo -e "${GREEN}${BOLD}Done. Check the Incidents page now.${NC}"
echo ""
