#!/bin/bash
set -e

# Wait up to 25s for API to be healthy
for i in $(seq 1 5); do
  STATUS=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8000/health || echo "000")
  if [ "$STATUS" = "200" ]; then
    echo "API is healthy."
    exit 0
  fi
  echo "Waiting for API... (attempt $i, status $STATUS)"
  sleep 5
done

echo "API failed to become healthy."
exit 1
