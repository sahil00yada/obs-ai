"""
LLM Reasoning Service.

Uses Anthropic Claude with prompt caching (system prompt cached via cache_control).
Falls back to raw signal summary if LLM times out or fails.
Temperature: 0.1 for reproducibility.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Optional

from app.config import settings

logger = logging.getLogger(__name__)

# Cached system prompt — sent once per session, billed at cache write on first call
SYSTEM_PROMPT = """You are an expert Site Reliability Engineer with 15 years of experience diagnosing production incidents.

You will receive a JSON context packet describing an anomaly, correlated signals, recent code deploys, external dependency status, and similar past incidents. The context includes a `service_description` field — use it to understand what the service does and what its metrics mean before reasoning about root causes.

Your job is to analyse this context and return a structured JSON root cause analysis.

Rules:
- Output ONLY valid JSON, no markdown, no prose outside JSON.
- Never hallucinate — only reference evidence present in the context.
- Every ranked cause must have an evidence field citing specific signals from the context.
- Fix commands must be runnable shell/kubectl/git commands.
- If confidence is below 0.4, say so honestly.

Output schema:
{
  "summary": "1-3 sentence plain-English description of what happened and likely why",
  "ranked_causes": [
    {
      "cause": "short description",
      "confidence": 0.0-1.0,
      "evidence": "specific signals that support this cause",
      "fix_command": "runnable command or null"
    }
  ],
  "blast_radius": {
    "affected_services": ["service names"],
    "estimated_users_impacted": 0,
    "severity": "P1|P2|P3|P4"
  },
  "recommended_action": "single most important immediate action",
  "confidence_overall": 0.0-1.0
}

Return at most 5 ranked causes. Rank by confidence descending."""

_anthropic_client = None
_openai_client = None


def _get_anthropic():
    global _anthropic_client
    if _anthropic_client is None:
        import anthropic
        _anthropic_client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)
    return _anthropic_client


def _get_openai():
    global _openai_client
    if _openai_client is None:
        from openai import AsyncOpenAI
        _openai_client = AsyncOpenAI(api_key=settings.openai_api_key)
    return _openai_client


async def generate_root_cause(context: dict) -> dict:
    """Main entry: call LLM with context, return structured root cause dict."""
    try:
        result = await asyncio.wait_for(
            _call_llm(context),
            timeout=settings.llm_timeout_seconds,
        )
        return result
    except asyncio.TimeoutError:
        logger.warning("LLM call timed out — using fallback")
        return _fallback_summary(context)
    except Exception as e:
        logger.error(f"LLM call failed: {e}")
        return _fallback_summary(context)


async def _call_llm(context: dict) -> dict:
    user_message = f"Analyse this incident context and return root cause JSON:\n\n{json.dumps(context, indent=2)}"

    if settings.llm_provider == "anthropic" and settings.anthropic_api_key:
        return await _call_anthropic(user_message)
    elif settings.openai_api_key:
        return await _call_openai(user_message)
    else:
        return _fallback_summary(context)


async def _call_anthropic(user_message: str) -> dict:
    client = _get_anthropic()
    response = await client.messages.create(
        model=settings.llm_model_anthropic,
        max_tokens=2000,
        temperature=0.1,
        system=[
            {
                "type": "text",
                "text": SYSTEM_PROMPT,
                "cache_control": {"type": "ephemeral"},  # prompt caching
            }
        ],
        messages=[{"role": "user", "content": user_message}],
    )
    raw = response.content[0].text.strip()
    return _parse_llm_response(raw)


async def _call_openai(user_message: str) -> dict:
    client = _get_openai()
    response = await client.chat.completions.create(
        model=settings.llm_model_openai,
        max_tokens=2000,
        temperature=0.1,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_message},
        ],
        response_format={"type": "json_object"},
    )
    raw = response.choices[0].message.content.strip()
    return _parse_llm_response(raw)


def _parse_llm_response(raw: str) -> dict:
    try:
        # Strip markdown code fences if present
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        return json.loads(raw.strip())
    except json.JSONDecodeError:
        logger.warning("LLM returned non-JSON response")
        return _error_result(raw)


def _fallback_summary(context: dict) -> dict:
    anomaly = context.get("anomaly", {})
    correlated = context.get("correlated_signals", [])
    deploys = context.get("deploy_events", [])
    degraded = context.get("degraded_deps", [])

    summary_parts = [
        f"Anomaly detected: {anomaly.get('metric')} on {anomaly.get('service')} "
        f"(z-score: {anomaly.get('z_score', 'N/A')}, "
        f"observed: {anomaly.get('observed')}, expected: {anomaly.get('expected')})."
    ]
    if degraded:
        summary_parts.append(f"External dependency degraded: {', '.join(degraded)}.")
    if deploys:
        summary_parts.append(f"{len(deploys)} deploy(s) in the preceding 2 hours.")
    if correlated:
        summary_parts.append(f"{len(correlated)} correlated metric anomalies detected.")
    summary_parts.append("LLM analysis unavailable — manual investigation recommended.")

    return {
        "summary": " ".join(summary_parts),
        "ranked_causes": [],
        "blast_radius": {"affected_services": [anomaly.get("service", "")], "estimated_users_impacted": 0, "severity": "P3"},
        "recommended_action": "investigate",
        "confidence_overall": 0.0,
        "_fallback": True,
    }


def _error_result(raw: str) -> dict:
    return {
        "summary": "LLM returned unparseable response. Raw output stored for review.",
        "ranked_causes": [],
        "blast_radius": {},
        "recommended_action": "investigate",
        "confidence_overall": 0.0,
        "_raw": raw[:500],
    }
