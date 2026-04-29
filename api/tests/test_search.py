"""
Tests for /v1/search/incidents semantic search endpoint.

Covers:
- Auth required
- Returns incidents with similarity > threshold
- Scoped to user's org
- Empty results when no matching incidents
- Embedding generation mocked (OpenAI not called in tests)
"""
from unittest.mock import AsyncMock, patch

import pytest

from tests.conftest import create_incident, create_service, create_vertical, make_auth_headers


FAKE_EMBEDDING = [0.1] * 1536


# ── Auth ───────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_search_requires_auth(client):
    resp = await client.get("/v1/search/incidents?q=database+error")
    assert resp.status_code == 401


# ── Search Results ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_search_empty_when_no_incidents(client, owner):
    with patch("app.api.search.embed_text", new_callable=AsyncMock) as mock_embed:
        mock_embed.return_value = FAKE_EMBEDDING
        resp = await client.get(
            "/v1/search/incidents?q=database+connection+error",
            headers=make_auth_headers(owner["user"]),
        )
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_search_returns_similar_incidents(client, db, owner):
    """
    When an incident has an embedding similar to the query, it should be returned.
    We mock embed_text to return the same embedding for both the incident and query,
    giving cosine similarity of 1.0 which exceeds the 0.70 threshold.
    """
    v = await create_vertical(db, owner["org"].id, "search-vert")
    svc, _ = await create_service(db, owner["org"].id, v.id, "search-svc")
    inc = await create_incident(db, svc.id, status="RESOLVED")

    # Store a fake embedding on the incident
    inc.embedding = FAKE_EMBEDDING
    await db.commit()

    with patch("app.api.search.embed_text", new_callable=AsyncMock) as mock_embed:
        mock_embed.return_value = FAKE_EMBEDDING  # identical → similarity = 1.0
        resp = await client.get(
            "/v1/search/incidents?q=any+query",
            headers=make_auth_headers(owner["user"]),
        )
    assert resp.status_code == 200
    # Should return the incident we stored
    results = resp.json()
    assert len(results) >= 1
    incident_ids = [r["id"] for r in results]
    assert str(inc.id) in incident_ids


@pytest.mark.asyncio
async def test_search_scoped_to_org(client, db, owner):
    """Incidents from another org should never appear in search results."""
    from tests.conftest import _create_user_and_org
    from app.models.org import UserRole

    other_user, other_org, _ = await _create_user_and_org(
        db, email="other_search@other.com", role=UserRole.OWNER, org_name="OtherSearchOrg"
    )
    other_v = await create_vertical(db, other_org.id, "other-search-vert")
    other_svc, _ = await create_service(db, other_org.id, other_v.id, "other-search-svc")
    other_inc = await create_incident(db, other_svc.id, status="RESOLVED")
    other_inc.embedding = FAKE_EMBEDDING
    await db.commit()

    with patch("app.api.search.embed_text", new_callable=AsyncMock) as mock_embed:
        mock_embed.return_value = FAKE_EMBEDDING
        resp = await client.get(
            "/v1/search/incidents?q=anything",
            headers=make_auth_headers(owner["user"]),
        )
    assert resp.status_code == 200
    incident_ids = [r["id"] for r in resp.json()]
    assert str(other_inc.id) not in incident_ids


@pytest.mark.asyncio
async def test_search_missing_query_param(client, owner):
    resp = await client.get("/v1/search/incidents", headers=make_auth_headers(owner["user"]))
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_search_embed_called_with_query(client, owner):
    with patch("app.api.search.embed_text", new_callable=AsyncMock) as mock_embed:
        mock_embed.return_value = FAKE_EMBEDDING
        await client.get(
            "/v1/search/incidents?q=high+latency+spike",
            headers=make_auth_headers(owner["user"]),
        )
    mock_embed.assert_called_once_with("high latency spike")
