#!/bin/bash
set -e

cd /home/ec2-user/obs-platform

if [ -f docker-compose.prod.yml ]; then
  docker compose -f docker-compose.prod.yml down --remove-orphans || true
fi
