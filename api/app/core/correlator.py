"""
Correlation engine.

Steps:
  1. External short-circuit (Redis health cache)
  2. Deploy correlation (2h lookback)
  3. Signal correlation (co-occurring anomalies in 30-min window)
  4. Log correlation (error spikes)
  5. Similarity search (pgvector top-5)
  6. Assemble context packet
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone, timedelta

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text

from app.database import get_redis
from app.models.observability import AnomalyEvent, DeployEvent, LogEntry, Incident
from app.models.service import Service

logger = logging.getLogger(__name__)


async def build_context_packet(
    anomaly: AnomalyEvent,
    service: Service,
    db: AsyncSession,
) -> dict:
    detected_at = anomaly.detected_at
    context: dict = {
        "anomaly": {
            "service": service.name,
            "service_description": service.description or "No description provided.",
            "metric": anomaly.metric_name,
            "z_score": anomaly.z_score,
            "observed": anomaly.observed_value,
            "expected": anomaly.expected_value,
            "detected_at": detected_at.isoformat(),
        },
        "external_deps": {},
        "deploy_events": [],
        "correlated_signals": [],
        "similar_incidents": [],
    }

    # Step 1 — External short-circuit
    redis = get_redis()
    if redis:
        pattern = "health:*"
        keys = await redis.keys(pattern)
        degraded = []
        for key in keys:
            val = await redis.get(key)
            if val:
                data = json.loads(val)
                if data.get("status") != "ok":
                    dep_name = key.decode().replace("health:", "") if isinstance(key, bytes) else key.replace("health:", "")
                    degraded.append(dep_name)
                    context["external_deps"][dep_name] = data
        if degraded:
            context["primary_cause"] = "EXTERNAL_DEPENDENCY"
            context["degraded_deps"] = degraded
            return context  # short-circuit

    # Step 2 — Deploy correlation (2h window)
    two_hours_ago = detected_at - timedelta(hours=2)
    deploys_r = await db.execute(
        select(DeployEvent)
        .where(
            DeployEvent.service_id == service.id,
            DeployEvent.event_at >= two_hours_ago,
            DeployEvent.event_at <= detected_at,
        )
        .order_by(DeployEvent.event_at.desc())
        .limit(5)
    )
    deploys = deploys_r.scalars().all()
    for d in deploys:
        minutes_before = (detected_at - d.event_at).total_seconds() / 60
        context["deploy_events"].append({
            "commit_sha": d.commit_sha,
            "pr_number": d.pr_number,
            "diff_summary": d.diff_summary,
            "author": d.author,
            "branch": d.branch,
            "event_at": d.event_at.isoformat(),
            "minutes_before_anomaly": round(minutes_before, 1),
        })

    # Step 3 — Signal correlation (other metrics anomalous in 30-min window)
    thirty_ago = detected_at - timedelta(minutes=30)
    other_anomalies_r = await db.execute(
        select(AnomalyEvent)
        .where(
            AnomalyEvent.service_id == service.id,
            AnomalyEvent.detected_at >= thirty_ago,
            AnomalyEvent.detected_at <= detected_at,
            AnomalyEvent.id != anomaly.id,
        )
        .limit(10)
    )
    for a in other_anomalies_r.scalars().all():
        context["correlated_signals"].append({
            "metric": a.metric_name,
            "z_score": a.z_score,
            "observed": a.observed_value,
            "expected": a.expected_value,
            "detected_at": a.detected_at.isoformat(),
        })

    # Step 4 — Log error spikes
    from sqlalchemy import func
    one_hour_ago = detected_at - timedelta(hours=1)
    err_r = await db.execute(
        select(func.count()).where(
            LogEntry.service_id == service.id,
            LogEntry.level.in_(["error", "ERROR", "critical", "CRITICAL"]),
            LogEntry.timestamp >= one_hour_ago,
            LogEntry.timestamp <= detected_at,
        )
    )
    context["error_log_count_1h"] = err_r.scalar_one()

    # Recent error messages
    recent_errors_r = await db.execute(
        select(LogEntry.message)
        .where(
            LogEntry.service_id == service.id,
            LogEntry.level.in_(["error", "ERROR"]),
            LogEntry.timestamp >= one_hour_ago,
        )
        .order_by(LogEntry.timestamp.desc())
        .limit(5)
    )
    context["recent_error_messages"] = [row[0] for row in recent_errors_r.fetchall()]

    # Step 5 — Similarity search (top-5 similar resolved incidents)
    if anomaly.metric_name:
        from app.core.rag import embed_text
        query_text = f"{service.name} {anomaly.metric_name} error"
        embedding = await embed_text(query_text)
        if embedding:
            import json as _json
            sql = text("""
                SELECT i.id, i.llm_summary, i.ranked_causes, i.opened_at,
                       1 - (i.embedding <=> CAST(:emb AS vector)) AS score
                FROM incidents i
                JOIN services s ON s.id = i.service_id
                WHERE s.org_id = :org_id
                  AND i.embedding IS NOT NULL
                  AND i.id != :current_id
                ORDER BY i.embedding <=> CAST(:emb AS vector)
                LIMIT 5
            """)
            try:
                rows = await db.execute(sql, {
                    "emb": _json.dumps(embedding),
                    "org_id": str(service.org_id),
                    "current_id": str(anomaly.id),  # placeholder
                })
                for row in rows.fetchall():
                    if row.score and row.score > 0.75:
                        causes = row.ranked_causes or []
                        context["similar_incidents"].append({
                            "id": str(row.id),
                            "summary": row.llm_summary,
                            "top_cause": causes[0].get("cause") if causes else None,
                            "opened_at": row.opened_at.isoformat(),
                            "similarity_score": round(row.score, 3),
                        })
            except Exception:
                pass  # pgvector not available or no incidents yet

    return context
