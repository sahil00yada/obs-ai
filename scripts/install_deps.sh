#!/bin/bash
set -e

# Install Docker if not present
if ! command -v docker &> /dev/null; then
  yum update -y
  yum install -y docker
  systemctl enable docker
  systemctl start docker
  usermod -aG docker ec2-user
fi

# Aggressively free disk space before each deploy
docker system prune -af 2>/dev/null || true   # removes all unused images, containers, networks, build cache

# Install docker-compose v2 plugin if not present
if ! docker compose version &> /dev/null; then
  mkdir -p /usr/local/lib/docker/cli-plugins
  curl -SL https://github.com/docker/compose/releases/download/v2.27.0/docker-compose-linux-x86_64 \
    -o /usr/local/lib/docker/cli-plugins/docker-compose
  chmod +x /usr/local/lib/docker/cli-plugins/docker-compose
fi
