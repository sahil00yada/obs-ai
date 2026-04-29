"""
LLM-powered commit review.

Sends a commit diff to Claude and returns structured findings in the same
shape the frontend expects:
  {
    "summary": str,
    "severity": "CRITICAL" | "WARNING" | "INFO" | "CLEAN",
    "confidence": 0-100,
    "findings": [
      {
        "category": "security" | "unusual_patterns" | "performance" | "code_quality",
        "severity": "CRITICAL" | "WARNING" | "INFO",
        "title": str,
        "description": str,
        "file_path": str | null,
        "recommendation": str
      }
    ]
  }
"""
from __future__ import annotations

import json
import logging
from typing import Any

logger = logging.getLogger(__name__)

REVIEW_SYSTEM_PROMPT = """You are a senior software engineer and security auditor performing automated code review on git commits.

Your job is to analyse a commit diff and return a structured JSON review covering security, performance, code quality, and unusual patterns.

Rules:
- Output ONLY valid JSON — no markdown fences, no prose outside JSON.
- Be specific: reference actual file names, line content, and variable names from the diff.
- Do not invent findings that aren't evidenced in the diff.
- If the commit is trivially safe (docs, formatting, minor config), return severity CLEAN with an empty findings array.
- Severity ladder: CRITICAL (exploitable vulnerability or data loss risk) > WARNING (risk under certain conditions) > INFO (suggestion) > CLEAN.
- Overall severity = highest finding severity. If no findings → CLEAN.
- confidence is your certainty in the overall assessment, 0–100.

Output schema (strict):
{
  "summary": "2-3 sentence plain-English description of what this commit does and its risk profile",
  "severity": "CRITICAL|WARNING|INFO|CLEAN",
  "confidence": 0-100,
  "findings": [
    {
      "category": "security|unusual_patterns|performance|code_quality",
      "severity": "CRITICAL|WARNING|INFO",
      "title": "short title",
      "description": "what the issue is and why it matters",
      "file_path": "path/to/file.ext or null",
      "recommendation": "concrete fix suggestion"
    }
  ]
}"""


async def _load_llm_config(org_id) -> tuple[str, str] | None:
    """Load provider + decrypted API key from DB (set via Settings UI)."""
    from app.database import AsyncSessionLocal
    from app.models.org import AlertChannel
    from app.services.encryption import decrypt_key
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(AlertChannel).where(
                AlertChannel.org_id == org_id,
                AlertChannel.channel_type == "llm_config",
            )
        )
        channel = result.scalar_one_or_none()
        if not channel:
            return None
        provider = channel.config.get("provider", "anthropic")
        encrypted_key = channel.config.get("encrypted_key", "")
        if not encrypted_key:
            return None
        try:
            api_key = decrypt_key(encrypted_key)
        except Exception:
            api_key = encrypted_key  # stored unencrypted (fallback)
        return provider, api_key


async def review_commit_diff(
    sha: str,
    message: str,
    author: str,
    repo: str,
    branch: str,
    diff: str,
    files_changed: int,
    org_id=None,
) -> dict[str, Any]:
    """Call LLM to review a commit diff. Provider + key loaded from DB."""

    llm = await _load_llm_config(org_id) if org_id else None

    if not llm:
        # Fall back to env vars only if they look like real keys
        from app.config import settings
        if settings.anthropic_api_key and settings.anthropic_api_key.startswith("sk-ant-api"):
            llm = ("anthropic", settings.anthropic_api_key)
        elif settings.openai_api_key and settings.openai_api_key.startswith("sk-"):
            llm = ("openai", settings.openai_api_key)

    if not llm:
        logger.warning("No LLM key configured — skipping review for %s", sha)
        return _fallback(sha, files_changed)

    provider, api_key = llm

    user_content = f"""Commit: {sha[:8]}
Repository: {repo}  Branch: {branch}
Author: {author}
Message: {message}

Files changed: {files_changed}

Diff:
{diff if diff else "(empty diff — binary files or no text changes)"}"""

    try:
        if provider == "openai":
            from openai import AsyncOpenAI
            from app.config import settings
            client = AsyncOpenAI(api_key=api_key)
            resp = await client.chat.completions.create(
                model=settings.llm_model_openai,
                temperature=0.1,
                max_tokens=2048,
                messages=[
                    {"role": "system", "content": REVIEW_SYSTEM_PROMPT},
                    {"role": "user", "content": user_content},
                ],
            )
            raw = resp.choices[0].message.content.strip()
        else:
            import anthropic
            from app.config import settings
            client = anthropic.AsyncAnthropic(api_key=api_key)
            resp = await client.messages.create(
                model=settings.llm_model_anthropic,
                max_tokens=2048,
                temperature=0.1,
                system=[{
                    "type": "text",
                    "text": REVIEW_SYSTEM_PROMPT,
                    "cache_control": {"type": "ephemeral"},
                }],
                messages=[{"role": "user", "content": user_content}],
            )
            raw = resp.content[0].text.strip()

        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        return json.loads(raw)

    except Exception as exc:
        logger.exception("Commit review LLM call failed for %s: %s", sha, exc)
        return _fallback(sha, files_changed)


def _fallback(sha: str, files_changed: int) -> dict[str, Any]:
    return {
        "summary": f"Automated review could not be completed for commit {sha[:8]}.",
        "severity": "INFO",
        "confidence": 0,
        "findings": [],
    }
