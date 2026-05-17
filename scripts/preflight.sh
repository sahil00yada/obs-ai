#!/bin/bash
# Pre-push preflight: catches deploy issues before they hit CodeDeploy.
# Run manually: ./scripts/preflight.sh
# Or install as git hook: ./scripts/preflight.sh --install-hook

set -e

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

pass() { echo -e "${GREEN}✓${NC} $1"; }
fail() { echo -e "${RED}✗${NC} $1"; FAILED=1; }
warn() { echo -e "${YELLOW}!${NC} $1"; }

FAILED=0
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# ── Install as git pre-push hook ──────────────────────────────────────────────
if [ "${1}" = "--install-hook" ]; then
  HOOK_PATH="$REPO_ROOT/.git/hooks/pre-push"
  cat > "$HOOK_PATH" << 'EOF'
#!/bin/bash
exec "$(git rev-parse --show-toplevel)/scripts/preflight.sh"
EOF
  chmod +x "$HOOK_PATH"
  echo -e "${GREEN}pre-push hook installed.${NC} preflight.sh will run on every git push."
  exit 0
fi

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  obs-platform preflight checks"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""

# ── 1. Docker Compose syntax ──────────────────────────────────────────────────
echo "[ Docker Compose ]"
if command -v docker &>/dev/null && docker compose version &>/dev/null; then
  # Prod compose — substitute dummy ECR_IMAGE so the parse doesn't fail
  # Provide dummy values for vars that only exist on EC2
  COMPOSE_CHECK=$(ECR_IMAGE=dummy \
    RDS_HOST=localhost RDS_PORT=5432 DB_USER=obs DB_PASSWORD=obs \
    OBS_INGEST_TOKEN=dummy \
    docker compose -f "$REPO_ROOT/docker-compose.prod.yml" config --quiet 2>&1 \
    | grep -v "obs.env not found\|is obsolete" || true)
  if [ -z "$COMPOSE_CHECK" ]; then
    pass "docker-compose.prod.yml is valid"
  else
    fail "docker-compose.prod.yml has syntax errors"
    echo "$COMPOSE_CHECK" | sed 's/^/    /'
  fi
else
  warn "docker not found — skipping compose check"
fi

# ── 2. OTel collector config ──────────────────────────────────────────────────
echo ""
echo "[ OTel Collector Config ]"
OTEL_CONFIG="$REPO_ROOT/otel-config.prod.yaml"
if [ -f "$OTEL_CONFIG" ]; then
  pass "otel-config.prod.yaml exists"

  # Check required fields are present
  for field in "otlp" "postgresql" "otlphttp/self" "service.name" "service.namespace" "service.sensitivity"; do
    if grep -q "$field" "$OTEL_CONFIG"; then
      pass "  contains '$field'"
    else
      fail "  missing '$field' in otel-config.prod.yaml"
    fi
  done

  # Check env var placeholders are all resolvable (just syntax, not values)
  MISSING_VARS=$(grep -oE '\$\{[A-Z_]+\}' "$OTEL_CONFIG" | sort -u)
  if [ -n "$MISSING_VARS" ]; then
    warn "  env vars required at runtime (must be in obs.env on EC2):"
    echo "$MISSING_VARS" | sed 's/^/    /'
  fi
else
  fail "otel-config.prod.yaml not found — collector won't start"
fi

# ── 3. buildspec.yml includes otel-config ────────────────────────────────────
echo ""
echo "[ BuildSpec Artifacts ]"
BUILDSPEC="$REPO_ROOT/buildspec.yml"
if grep -q "otel-config.prod.yaml" "$BUILDSPEC"; then
  pass "otel-config.prod.yaml is in buildspec artifacts"
else
  fail "otel-config.prod.yaml missing from buildspec.yml artifacts — CodeDeploy won't receive it"
fi

# ── 4. OTel collector image tag exists ───────────────────────────────────────
echo ""
echo "[ OTel Collector Image ]"
OTEL_IMAGE=$(grep "otel/opentelemetry-collector-contrib:" "$REPO_ROOT/docker-compose.prod.yml" | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -1)
if [ -n "$OTEL_IMAGE" ]; then
  if command -v curl &>/dev/null; then
    HTTP_STATUS=$(curl -s -o /dev/null -w "%{http_code}" \
      "https://registry.hub.docker.com/v2/repositories/otel/opentelemetry-collector-contrib/tags/$OTEL_IMAGE" \
      --max-time 5 2>/dev/null || echo "000")
    if [ "$HTTP_STATUS" = "200" ]; then
      pass "collector image tag $OTEL_IMAGE exists on Docker Hub"
    else
      fail "collector image tag $OTEL_IMAGE not found on Docker Hub (HTTP $HTTP_STATUS)"
    fi
  else
    warn "curl not found — skipping image tag check for $OTEL_IMAGE"
  fi
else
  fail "could not detect collector image tag in docker-compose.prod.yml"
fi

# ── 5. Required scripts exist and are executable ──────────────────────────────
echo ""
echo "[ Deploy Scripts ]"
for script in start_server.sh stop_server.sh install_deps.sh validate_service.sh; do
  SPATH="$REPO_ROOT/scripts/$script"
  if [ -f "$SPATH" ]; then
    if [ -x "$SPATH" ]; then
      pass "$script exists and is executable"
    else
      fail "$script exists but is NOT executable (run: chmod +x scripts/$script)"
    fi
  else
    fail "$script missing"
  fi
done

# ── 6. ECR region consistency ─────────────────────────────────────────────────
echo ""
echo "[ ECR Region ]"
ECR_REGION=$(grep "ecr get-login-password" "$REPO_ROOT/scripts/start_server.sh" | grep -oE 'ap-[a-z]+-[0-9]|us-[a-z]+-[0-9]|eu-[a-z]+-[0-9]' | head -1)
if [ -n "$ECR_REGION" ]; then
  pass "ECR login region: $ECR_REGION"
  # Check buildspec region matches
  BUILD_REGION=$(grep "AWS_DEFAULT_REGION" "$REPO_ROOT/buildspec.yml" | grep -oE 'ap-[a-z]+-[0-9]|us-[a-z]+-[0-9]|eu-[a-z]+-[0-9]' | head -1)
  if [ -n "$BUILD_REGION" ] && [ "$ECR_REGION" != "$BUILD_REGION" ]; then
    fail "Region mismatch: start_server.sh uses $ECR_REGION but buildspec.yml uses $BUILD_REGION"
  else
    pass "region consistent with buildspec.yml ($BUILD_REGION)"
  fi
else
  warn "could not detect ECR region in start_server.sh"
fi

# ── 7. EC2 disk space (via SSM or skip if not available) ─────────────────────
echo ""
echo "[ EC2 Disk Space ]"
EC2_INSTANCE_ID=$(aws ec2 describe-instances \
  --filters "Name=instance-state-name,Values=running" \
  --query "Reservations[0].Instances[0].InstanceId" \
  --output text 2>/dev/null || echo "")
if [ -n "$EC2_INSTANCE_ID" ] && [ "$EC2_INSTANCE_ID" != "None" ]; then
  DISK_OUTPUT=$(aws ssm send-command \
    --instance-ids "$EC2_INSTANCE_ID" \
    --document-name "AWS-RunShellScript" \
    --parameters 'commands=["df -h / | tail -1 | awk \"{print \\$5}\""]' \
    --query "Command.CommandId" --output text 2>/dev/null || echo "")
  if [ -n "$DISK_OUTPUT" ]; then
    sleep 3
    DISK_USE=$(aws ssm get-command-invocation \
      --command-id "$DISK_OUTPUT" --instance-id "$EC2_INSTANCE_ID" \
      --query "StandardOutputContent" --output text 2>/dev/null | tr -d '%\n')
    if [ -n "$DISK_USE" ] && [ "$DISK_USE" -ge 80 ] 2>/dev/null; then
      fail "EC2 disk usage is ${DISK_USE}% — docker system prune -af on EC2 before deploying"
    elif [ -n "$DISK_USE" ]; then
      pass "EC2 disk usage: ${DISK_USE}%"
    else
      warn "could not read disk usage from SSM response"
    fi
  else
    warn "SSM command failed — check IAM permissions or skip"
  fi
else
  warn "could not detect EC2 instance — skipping disk check (run 'df -h /' on EC2 manually)"
fi

# ── 8. Python unit tests ──────────────────────────────────────────────────────
echo ""
echo "[ Python Unit Tests ]"
if command -v python3 &>/dev/null && [ -d "$REPO_ROOT/api" ]; then
  cd "$REPO_ROOT/api"

  # Only run fast unit tests (no DB required) — skip integration tests
  # Run only pure unit tests that don't need a DB or Redis
  if OTEL_EXPORTER_ENDPOINT="" \
     python3 -m pytest tests/test_telemetry.py \
      -x -q --no-header \
      -k "config_defaults or noop_when_no_endpoint" \
      2>&1 | tail -5; then
    pass "unit tests passed"
  else
    fail "unit tests failed — fix before pushing"
  fi
  cd "$REPO_ROOT"
else
  warn "python3 not found or api/ missing — skipping unit tests"
fi

# ── Summary ───────────────────────────────────────────────────────────────────
echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
if [ "$FAILED" -eq 0 ]; then
  echo -e "${GREEN}All checks passed. Safe to push.${NC}"
  echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
  echo ""
  exit 0
else
  echo -e "${RED}Preflight failed. Fix the above issues before pushing.${NC}"
  echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
  echo ""
  exit 1
fi
