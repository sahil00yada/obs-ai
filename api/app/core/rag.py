"""
JIT RAG helper.

Embeds text using OpenAI text-embedding-3-small.
Used for: incident embedding storage, semantic search queries, deploy diff ranking.
"""
from __future__ import annotations

import logging
from typing import Optional, List

from app.config import settings

logger = logging.getLogger(__name__)

_openai_client = None


def _get_openai():
    global _openai_client
    if _openai_client is None:
        from openai import AsyncOpenAI
        _openai_client = AsyncOpenAI(api_key=settings.openai_api_key or "placeholder")
    return _openai_client


async def embed_text(text: str) -> Optional[List[float]]:
    """Return a 1536-dim embedding vector for the given text, or None on failure."""
    if not settings.openai_api_key:
        return None
    try:
        client = _get_openai()
        response = await client.embeddings.create(
            model="text-embedding-3-small",
            input=text[:8000],  # truncate to avoid token limit
        )
        return response.data[0].embedding
    except Exception as e:
        logger.warning(f"Embedding failed: {e}")
        return None


async def rank_commits_by_relevance(
    error_text: str,
    commits: List[dict],
    top_k: int = 3,
) -> List[dict]:
    """
    Given an error string and a list of commit dicts ({sha, message, diff_summary}),
    return the top_k most semantically relevant commits.
    Falls back to returning all commits if embedding unavailable.
    """
    if len(commits) <= top_k or not settings.openai_api_key:
        return commits[:top_k]

    import numpy as np

    error_emb = await embed_text(error_text)
    if not error_emb:
        return commits[:top_k]

    scored = []
    for commit in commits:
        commit_text = f"{commit.get('message', '')} {commit.get('diff_summary', '')}"
        commit_emb = await embed_text(commit_text)
        if commit_emb:
            # Cosine similarity
            a = np.array(error_emb)
            b = np.array(commit_emb)
            score = float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))
            scored.append((score, commit))
        else:
            scored.append((0.0, commit))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [c for _, c in scored[:top_k]]
