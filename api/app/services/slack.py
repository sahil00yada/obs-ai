"""
Slack Block Kit notifier.
Posts incident summaries with Confirm / Dismiss / I Fixed It buttons.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Optional

import httpx

from app.config import settings

if TYPE_CHECKING:
    from app.models.observability import Incident
    from app.models.service import Service

logger = logging.getLogger(__name__)

SEVERITY_EMOJI = {"P1": "🔴", "P2": "🟠", "P3": "🟡", "P4": "🔵"}


async def send_incident_alert(incident, service, llm_result: dict) -> None:
    if not settings.slack_webhook_url:
        logger.info(f"[SLACK SKIPPED] Incident {incident.id} — no webhook configured")
        _print_terminal_alert(incident, service, llm_result)
        return

    ranked_causes = llm_result.get("ranked_causes", [])
    top_cause = ranked_causes[0] if ranked_causes else {}
    summary = llm_result.get("summary", "No summary available.")
    confidence = llm_result.get("confidence_overall", 0.0)
    action = llm_result.get("recommended_action", "investigate")
    severity_emoji = SEVERITY_EMOJI.get(incident.severity.value, "⚪")

    # Build Block Kit message
    blocks = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": f"{severity_emoji} {incident.severity.value} Incident — {service.name}",
            },
        },
        {"type": "divider"},
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": f"*Summary*\n{summary}"},
        },
    ]

    # Top cause block
    if top_cause:
        fix_cmd = top_cause.get("fix_command")
        cause_text = f"*Top Cause* ({int(top_cause.get('confidence', 0) * 100)}% confidence)\n{top_cause.get('cause', '')}\n_{top_cause.get('evidence', '')}_"
        if fix_cmd:
            cause_text += f"\n```{fix_cmd}```"
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": cause_text}})

    # Correlated signals
    correlated = llm_result.get("correlated_signals") or []
    if correlated:
        signal_lines = "\n".join(
            f"• {s.get('metric', '')} z={s.get('z_score', '')} @ {s.get('detected_at', '')[:16]}"
            for s in correlated[:3]
        )
        blocks.append({
            "type": "section",
            "text": {"type": "mrkdwn", "text": f"*Correlated Signals*\n{signal_lines}"},
        })

    # Action buttons
    blocks.append({
        "type": "actions",
        "elements": [
            {
                "type": "button",
                "text": {"type": "plain_text", "text": "✅ Confirm Real Incident"},
                "style": "primary",
                "value": f"confirm:{incident.id}",
                "action_id": "feedback_confirm",
            },
            {
                "type": "button",
                "text": {"type": "plain_text", "text": "❌ False Positive"},
                "style": "danger",
                "value": f"dismiss:{incident.id}",
                "action_id": "feedback_dismiss",
            },
            {
                "type": "button",
                "text": {"type": "plain_text", "text": "🔧 I Fixed It"},
                "value": f"fixed:{incident.id}",
                "action_id": "feedback_fixed",
            },
        ],
    })

    # Footer
    blocks.append({
        "type": "context",
        "elements": [
            {
                "type": "mrkdwn",
                "text": f"Confidence: {int(confidence * 100)}% • Action: {action} • ID: `{str(incident.id)[:8]}`",
            }
        ],
    })

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(settings.slack_webhook_url, json={"blocks": blocks})
            if resp.status_code != 200:
                logger.warning(f"Slack webhook returned {resp.status_code}: {resp.text}")
    except Exception as e:
        logger.error(f"Slack notification failed: {e}")

    _print_terminal_alert(incident, service, llm_result)


def _print_terminal_alert(incident, service, llm_result: dict) -> None:
    summary = llm_result.get("summary", "")
    causes = llm_result.get("ranked_causes", [])
    print(f"\n{'='*60}")
    print(f"  INCIDENT [{incident.severity.value}] — {service.name}")
    print(f"{'='*60}")
    print(f"  {summary}")
    for i, c in enumerate(causes[:3], 1):
        print(f"\n  {i}. {c.get('cause')} ({int(c.get('confidence', 0)*100)}%)")
        print(f"     Evidence: {c.get('evidence', '')}")
        if c.get("fix_command"):
            print(f"     Fix: {c.get('fix_command')}")
    print(f"{'='*60}\n")
