#!/bin/bash
set -e

cd /home/ec2-user/obs-platform

# Read the image tag written by CodeBuild
IMAGE_TAG=$(cat image_tag.txt)
ECR_REPO_URI=$(aws ssm get-parameter --name /obs/ecr-repo-uri --query Parameter.Value --output text)

export ECR_IMAGE="${ECR_REPO_URI}:${IMAGE_TAG}"

# Authenticate with ECR (token expires every 12h, always refresh)
aws ecr get-login-password --region ap-south-1 | docker login --username AWS --password-stdin "$ECR_REPO_URI"

# Pull the new API image
docker pull "$ECR_IMAGE"

# Run DB migrations
docker run --rm \
  --network host \
  --env-file /home/ec2-user/obs.env \
  "$ECR_IMAGE" \
  alembic upgrade head

# Start all services (nginx, api, redis)
docker compose -f docker-compose.prod.yml up -d
