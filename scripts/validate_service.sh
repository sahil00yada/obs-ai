#!/bin/bash
set -e

for i in $(seq 1 5); do
  STATUS=$(curl -s -o /dev/null -w "%{http_code}" http://localhost/health || echo "000")
  if [ "$STATUS" = "200" ]; then
    echo "Service is healthy."
    exit 0
  fi
  echo "Waiting for service... (attempt $i, status $STATUS)"
  sleep 5
done

echo "Service failed to become healthy."
exit 1
