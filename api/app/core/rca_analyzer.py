"""
Root Cause Analysis engine.

Called after an incident is auto-created. Collects:
  - Error span details (routes, status codes, durations)
  - Recent error logs
  - Recent commits from connected GitHub integrations
  - Z-score vs historical baseline
  - Metric trends (p95 latency, error rate)

Then calls the LLM for a detailed summary + ranked causes + fix recommendations.
Updates the Incident row in-place.
"""
from __future__ import annotations

import logging
import math
import statistics
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import AsyncSessionLocal
from app.models.observability import (
    AnomalyEvent, Baseline, Incident, IncidentSeverity, LogEntry, MetricWindow,
)
from app.models.service import Service, Vertical, VerticalIntegration
from app.models.service import CommitReview

logger = logging.getLogger(__name__)


# ── Public entry point ────────────────────────────────────────────────────────

async def run_rca(incident_id: str, span_batch: list[dict]) -> None:
    """
    Full RCA pipeline. Safe to call as a fire-and-forget background task.
    span_batch: the list of span dicts from _extract_spans() that triggered the incident.
    """
    try:
        async with AsyncSessionLocal() as db:
            incident_r = await db.execute(select(Incident).where(Incident.id == UUID(incident_id)))
            incident = incident_r.scalar_one_or_none()
            if not incident:
                return

            svc_r = await db.execute(select(Service).where(Service.id == incident.service_id))
            svc = svc_r.scalar_one_or_none()
            if not svc:
                return

            context = await _collect_context(db, svc, span_batch)

            # Abort if there's no signal — prevents hallucination on re-runs of closed incidents
            if context["total_spans"] == 0 and not context["recent_error_logs"]:
                incident.llm_summary = (
                    "No span or log data available for this incident window. "
                    "This may be a false positive or the incident window has expired. "
                    "Mark as False Positive if no real impact was observed."
                )
                incident.ranked_causes = []
                incident.code_context = None
                await db.commit()
                return

            analysis = await _call_llm(svc, context)

            incident.llm_summary = analysis["summary"]
            incident.ranked_causes = analysis["ranked_causes"]
            incident.correlated_signals = analysis["correlated_signals"]
            incident.code_context = analysis.get("code_context")
            # Upgrade severity if LLM agrees
            if analysis.get("severity") == "P1":
                incident.severity = IncidentSeverity.P1

            # Persist z-score as AnomalyEvent
            if context["z_score"] is not None:
                anomaly = AnomalyEvent(
                    service_id=svc.id,
                    metric_name="http.error_rate",
                    z_score=context["z_score"],
                    observed_value=context["current_error_rate"],
                    expected_value=context["baseline_error_rate"],
                    detected_at=datetime.now(timezone.utc),
                    incident_id=incident.id,
                )
                db.add(anomaly)

            await db.commit()
            logger.info("RCA complete for incident %s", incident_id)

    except Exception as e:
        logger.exception("RCA failed for incident %s: %s", incident_id, e)


# ── Context collection ────────────────────────────────────────────────────────

async def _collect_context(db: AsyncSession, svc: Service, span_batch: list[dict]) -> dict:
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(minutes=10)

    # ── 1. Span error analysis ────────────────────────────────────────────────
    error_spans = [s for s in span_batch if s["is_error"]]
    total_spans = len(span_batch)
    current_error_rate = len(error_spans) / total_spans if total_spans else 0

    # Group errors by route/name and status code
    route_errors: dict[str, dict] = {}
    for s in error_spans:
        name = s.get("name") or "unknown"
        code = s.get("status_code") or "ERR"
        key = f"{name}"
        if key not in route_errors:
            route_errors[key] = {"count": 0, "codes": set(), "avg_duration_ms": []}
        route_errors[key]["count"] += 1
        route_errors[key]["codes"].add(str(code))
        dur = s.get("duration_ns", 0)
        if dur:
            route_errors[key]["avg_duration_ms"].append(dur / 1e6)

    # Compute avg durations
    route_summary = []
    for route, data in sorted(route_errors.items(), key=lambda x: -x[1]["count"]):
        avg_ms = (
            round(statistics.mean(data["avg_duration_ms"]), 1)
            if data["avg_duration_ms"] else None
        )
        route_summary.append({
            "route": route,
            "errors": data["count"],
            "codes": sorted(data["codes"]),
            "avg_duration_ms": avg_ms,
        })

    # ── 2. P95 latency from current span batch ────────────────────────────────
    durations_ms = [
        s["duration_ns"] / 1e6 for s in span_batch if s.get("duration_ns", 0) > 0
    ]
    p95_latency_ms = None
    if len(durations_ms) >= 2:
        durations_ms.sort()
        idx = int(len(durations_ms) * 0.95)
        p95_latency_ms = round(durations_ms[min(idx, len(durations_ms) - 1)], 1)

    # ── 3. Baseline + Z-score ─────────────────────────────────────────────────
    baseline_error_rate, z_score = await _compute_z_score(db, svc.id, current_error_rate, now)

    # ── 4. Recent error logs (last 10 min) ───────────────────────────────────
    log_r = await db.execute(
        select(LogEntry)
        .where(
            LogEntry.service_id == svc.id,
            LogEntry.timestamp >= window_start,
            LogEntry.level.in_(["error", "warn", "warning", "critical", "fatal"]),
        )
        .order_by(LogEntry.timestamp.desc())
        .limit(20)
    )
    recent_logs = [
        {"level": l.level, "message": l.message, "time": l.timestamp.isoformat()}
        for l in log_r.scalars().all()
    ]

    # ── 5. P95 latency trend (last 1h from MetricWindow) ─────────────────────
    metric_r = await db.execute(
        select(MetricWindow)
        .where(
            MetricWindow.service_id == svc.id,
            MetricWindow.window_start >= now - timedelta(hours=1),
        )
        .order_by(MetricWindow.window_start.desc())
        .limit(30)
    )
    metric_windows = metric_r.scalars().all()
    p95_trend = [
        {"time": m.window_start.isoformat(), "p95_ms": m.p95, "errors": m.error_count}
        for m in metric_windows
    ]

    # ── 6. Recent commits from GitHub integration ────────────────────────────
    recent_commits = []
    if svc.vertical_id:
        vertical_r = await db.execute(select(Vertical).where(Vertical.id == svc.vertical_id))
        vertical = vertical_r.scalar_one_or_none()
        if vertical:
            commit_r = await db.execute(
                select(CommitReview)
                .where(CommitReview.vertical_id == svc.vertical_id)
                .order_by(CommitReview.reviewed_at.desc())
                .limit(5)
            )
            for c in commit_r.scalars().all():
                recent_commits.append({
                    "sha": c.commit_sha[:8],
                    "message": c.commit_message,
                    "author": c.author,
                    "files_changed": c.files_changed,
                    "lines_added": c.lines_added,
                    "lines_deleted": c.lines_deleted,
                    "severity": c.severity,
                    "summary": c.summary,
                    "reviewed_at": c.reviewed_at.isoformat() if c.reviewed_at else None,
                })

    return {
        "total_spans": total_spans,
        "error_spans": len(error_spans),
        "current_error_rate": current_error_rate,
        "baseline_error_rate": baseline_error_rate,
        "z_score": z_score,
        "p95_latency_ms": p95_latency_ms,
        "top_failing_routes": route_summary[:5],
        "recent_error_logs": recent_logs,
        "metric_trend": p95_trend,
        "recent_commits": recent_commits,
    }


async def _compute_z_score(
    db: AsyncSession, service_id: UUID, current_rate: float, now: datetime
) -> tuple[float, float | None]:
    """Compare current error rate against historical rolling average."""
    hist_start = now - timedelta(hours=24)
    r = await db.execute(
        select(MetricWindow)
        .where(
            MetricWindow.service_id == service_id,
            MetricWindow.window_start >= hist_start,
            MetricWindow.total_count > 0,
        )
        .order_by(MetricWindow.window_start)
    )
    windows = r.scalars().all()

    if len(windows) < 3:
        # Not enough history — use a rough baseline of 2% error rate
        baseline = 0.02
        z = (current_rate - baseline) / 0.05 if current_rate > baseline else 0.0
        return baseline, round(z, 2)

    historical_rates = [
        w.error_count / w.total_count for w in windows if w.total_count > 0
    ]
    mean = statistics.mean(historical_rates)
    try:
        std = statistics.stdev(historical_rates)
    except Exception:
        std = 0.0

    if std < 0.001:
        std = 0.01  # avoid division by zero for very stable services

    z = (current_rate - mean) / std
    return round(mean, 4), round(z, 2)


# ── LLM call ─────────────────────────────────────────────────────────────────

async def _call_llm(svc: Service, ctx: dict) -> dict:
    from app.core.commit_reviewer import _load_llm_config

    org_id = str(svc.org_id)
    llm = await _load_llm_config(org_id)

    if not llm:
        return _fallback_analysis(svc, ctx)

    provider, api_key = llm
    prompt = _build_prompt(svc, ctx)

    try:
        if provider == "anthropic":
            import anthropic
            client = anthropic.AsyncAnthropic(api_key=api_key)
            resp = await client.messages.create(
                model="claude-opus-4-7",
                max_tokens=1500,
                messages=[{"role": "user", "content": prompt}],
            )
            raw = resp.content[0].text
        else:
            from openai import AsyncOpenAI
            client = AsyncOpenAI(api_key=api_key)
            resp = await client.chat.completions.create(
                model="gpt-4o",
                max_tokens=1500,
                messages=[{"role": "user", "content": prompt}],
            )
            raw = resp.choices[0].message.content

        return _parse_llm_response(raw, ctx)

    except Exception as e:
        logger.exception("LLM call failed during RCA: %s", e)
        return _fallback_analysis(svc, ctx)


def _build_prompt(svc: Service, ctx: dict) -> str:
    error_rate_pct = round(ctx["current_error_rate"] * 100, 1)
    baseline_pct = round((ctx["baseline_error_rate"] or 0) * 100, 1)
    z = ctx["z_score"]

    routes_text = ""
    for r in ctx["top_failing_routes"]:
        dur = f", avg {r['avg_duration_ms']}ms" if r["avg_duration_ms"] else ""
        routes_text += f"  - {r['route']}: {r['errors']} errors, codes={r['codes']}{dur}\n"

    logs_text = ""
    for l in ctx["recent_error_logs"][:10]:
        logs_text += f"  [{l['level'].upper()}] {l['message']}\n"

    commits_text = ""
    for c in ctx["recent_commits"]:
        commits_text += (
            f"  - {c['sha']} by {c['author']}: \"{c['message']}\" "
            f"(+{c['lines_added']}/-{c['lines_deleted']} lines, reviewer_risk={c['severity']})\n"
        )
        if c.get("summary"):
            commits_text += f"    Review: {c['summary']}\n"

    # Find the highest-risk commit to surface in correlated_signals (may be "none")
    risky_commit_label = "none"
    if ctx["recent_commits"]:
        high_risk = next((c for c in ctx["recent_commits"] if c["severity"] in ("high", "critical")), None)
        if high_risk:
            risky_commit_label = f"{high_risk['sha']}: {high_risk['message']}"

    return f"""You are an expert SRE analyzing a production incident. Provide a root cause analysis based ONLY on the evidence below — do NOT assume a commit caused the failure unless a commit's changed files directly relate to the failing route or operation.

## Incident Context
- Service: {svc.name} (environment: {svc.environment})
- Current error rate: {error_rate_pct}% ({ctx['error_spans']}/{ctx['total_spans']} spans)
- Historical baseline: {baseline_pct}%
- Z-score: {z} (standard deviations above baseline)
- P95 latency: {ctx['p95_latency_ms']}ms

## Failing Routes/Operations
{routes_text or '  (no route detail available)'}

## Recent Error Logs (last 10 min)
{logs_text or '  (no error logs captured)'}

## Recent Git Commits (reviewer_risk is an automated score — only blame a commit if its changed files are semantically related to the failing operation)
{commits_text or '  (no GitHub integration connected)'}

## Known benign errors (do NOT flag these as root causes)
- "BUSYGROUP Consumer Group name already exists" — Redis returns this on every app restart when the consumer group already exists. It is caught and ignored in code. Not a bug.

## Hard rules
- If ranked_causes evidence comes only from commits and NOT from logs or span data, set confidence below 0.3 and say so explicitly.
- Never invent file paths. Only list files under "likely_files" if the failing route name directly maps to a known file pattern.

## Instructions
Respond in this exact JSON format (no markdown, no code fences):
{{
  "summary": "2-3 sentence plain-English description of what is failing and likely why",
  "severity": "P1 or P2",
  "ranked_causes": [
    {{"rank": 1, "cause": "...", "evidence": "specific log line or span detail that supports this", "confidence": 0.0-1.0}},
    {{"rank": 2, "cause": "...", "evidence": "...", "confidence": 0.0-1.0}}
  ],
  "correlated_signals": {{
    "z_score": {z},
    "error_rate_vs_baseline": "{error_rate_pct}% vs {baseline_pct}% baseline",
    "top_failing_route": "{ctx['top_failing_routes'][0]['route'] if ctx['top_failing_routes'] else 'unknown'}",
    "recent_risky_commit": "{risky_commit_label}"
  }},
  "code_context": {{
    "likely_files": ["only real file paths from the codebase that are directly involved — do not guess"],
    "fix_recommendation": "Specific actionable fix — what to change and where",
    "immediate_actions": ["action 1", "action 2"]
  }}
}}"""


def _parse_llm_response(raw: str, ctx: dict) -> dict:
    import json, re
    # Try progressively looser extraction strategies
    attempts = [
        raw.strip(),
        re.sub(r"```(?:json)?\s*|\s*```", "", raw).strip(),
    ]
    # Also try extracting the first {...} block
    m = re.search(r'\{[\s\S]*\}', raw)
    if m:
        attempts.append(m.group(0))

    for text in attempts:
        try:
            data = json.loads(text)
            if isinstance(data, dict) and "summary" in data:
                return data
        except Exception:
            continue

    # Nothing parsed — build a minimal dict from the raw text
    logger.warning("Could not parse LLM JSON response, extracting manually")
    summary_match = re.search(r'"summary"\s*:\s*"([^"]+)"', raw)
    summary = summary_match.group(1) if summary_match else raw[:400]
    return {
        "summary": summary,
        "severity": "P2",
        "ranked_causes": [],
        "correlated_signals": {"z_score": ctx.get("z_score")},
        "code_context": None,
    }


def _fallback_analysis(svc: Service, ctx: dict) -> dict:
    error_rate_pct = round(ctx["current_error_rate"] * 100, 1)
    top_route = ctx["top_failing_routes"][0]["route"] if ctx["top_failing_routes"] else "unknown"
    return {
        "summary": (
            f"{error_rate_pct}% of spans returned errors for '{svc.name}'. "
            f"Highest failure rate on: {top_route}. "
            f"Z-score {ctx['z_score']} — significantly above baseline. LLM key not configured; connect one in Settings for full RCA."
        ),
        "severity": "P1" if ctx["current_error_rate"] >= 0.5 else "P2",
        "ranked_causes": [
            {"rank": 1, "cause": f"High error rate on {top_route}", "evidence": f"{ctx['error_spans']}/{ctx['total_spans']} spans errored", "confidence": 0.7},
        ],
        "correlated_signals": {
            "z_score": ctx["z_score"],
            "error_rate_vs_baseline": f"{error_rate_pct}% vs {round((ctx['baseline_error_rate'] or 0)*100,1)}% baseline",
            "top_failing_route": top_route,
        },
        "code_context": {
            "fix_recommendation": "Check logs for stack traces. Connect an LLM in Settings for AI-powered fix recommendations.",
            "immediate_actions": ["Review recent deployments", "Check database/external service connectivity"],
        },
    }


def _fallback_analysis_from_text(raw: str, ctx: dict) -> dict:
    return {
        "summary": raw[:500] if raw else "RCA analysis unavailable.",
        "ranked_causes": [],
        "correlated_signals": {"z_score": ctx.get("z_score")},
        "code_context": None,
    }
