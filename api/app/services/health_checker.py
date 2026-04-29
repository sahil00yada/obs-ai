"""
External dependency health checker.
Pings registered URLs every 60s and caches result in Redis.
"""
import json
import logging
import time
from datetime import datetime, timezone

import httpx

from app.database import get_redis

logger = logging.getLogger(__name__)

DEFAULT_DEPENDENCIES = [
    {"name": "stripe", "url": "https://status.stripe.com/api/v2/status.json"},
    {"name": "aws", "url": "https://health.aws.amazon.com/health/status"},
    {"name": "twilio", "url": "https://status.twilio.com/api/v2/status.json"},
    {"name": "sendgrid", "url": "https://status.sendgrid.com/api/v2/status.json"},
]


async def run_health_checks() -> None:
    """Check all registered external dependencies and cache results."""
    redis = get_redis()
    async with httpx.AsyncClient(timeout=5.0) as client:
        for dep in DEFAULT_DEPENDENCIES:
            try:
                start = time.monotonic()
                resp = await client.get(dep["url"])
                latency_ms = round((time.monotonic() - start) * 1000, 1)
                is_ok = resp.status_code < 400
                data = {
                    "status": "ok" if is_ok else "degraded",
                    "latency_ms": latency_ms,
                    "http_status": resp.status_code,
                    "checked_at": datetime.now(timezone.utc).isoformat(),
                }
            except Exception as e:
                data = {
                    "status": "down",
                    "error": str(e)[:100],
                    "checked_at": datetime.now(timezone.utc).isoformat(),
                }
                logger.warning(f"Health check failed for {dep['name']}: {e}")

            if redis:
                await redis.setex(
                    f"health:{dep['name']}",
                    300,  # 5-minute TTL
                    json.dumps(data),
                )
