#!/bin/bash
set -e

MAX_ATTEMPTS=20
SLEEP_SECONDS=5

echo "Validating service health (up to $((MAX_ATTEMPTS * SLEEP_SECONDS))s)..."

for i in $(seq 1 $MAX_ATTEMPTS); do
  STATUS=$(curl -s -o /dev/null -w "%{http_code}" http://localhost/health || echo "000")
  if [ "$STATUS" = "200" ]; then
    echo "Service is healthy."

    # Extra: verify all expected containers are running
    EXPECTED=("obs-redis" "obs-api" "obs-nginx" "obs-otel-collector")
    ALL_UP=true
    for container in "${EXPECTED[@]}"; do
      STATE=$(docker inspect -f '{{.State.Running}}' "$container" 2>/dev/null || echo "false")
      if [ "$STATE" != "true" ]; then
        echo "WARNING: container $container is not running"
        ALL_UP=false
      fi
    done

    if [ "$ALL_UP" = true ]; then
      echo "All containers running."
    else
      echo "Some containers are not running — check docker logs."
      exit 1
    fi

    exit 0
  fi
  echo "Waiting for service... (attempt $i/$MAX_ATTEMPTS, status $STATUS)"
  sleep $SLEEP_SECONDS
done

echo "Service failed to become healthy after $((MAX_ATTEMPTS * SLEEP_SECONDS))s."
echo "--- obs-api logs (last 30 lines) ---"
docker logs obs-api --tail 30 2>&1 || true
exit 1
