from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text
from typing import List

from app.database import get_db
from app.models.org import User
from app.models.service import Service
from app.models.observability import Incident
from app.middleware.auth import get_current_user
from app.schemas.incident import SimilarIncident

router = APIRouter(prefix="/v1/search", tags=["search"])


@router.get("/incidents", response_model=List[SimilarIncident])
async def search_incidents(
    q: str = Query(..., min_length=3),
    limit: int = Query(5, le=20),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Semantic search over resolved incidents using pgvector cosine similarity."""
    from app.core.rag import embed_text
    query_embedding = await embed_text(q)
    if not query_embedding:
        return []

    # pgvector cosine distance query scoped to org
    sql = text("""
        SELECT
            i.id,
            s.name AS service_name,
            i.llm_summary,
            i.ranked_causes,
            i.opened_at,
            1 - (i.embedding <=> CAST(:embedding AS vector)) AS similarity_score
        FROM incidents i
        JOIN services s ON s.id = i.service_id
        WHERE s.org_id = :org_id
          AND i.embedding IS NOT NULL
          AND 1 - (i.embedding <=> CAST(:embedding AS vector)) > 0.70
        ORDER BY i.embedding <=> CAST(:embedding AS vector)
        LIMIT :limit
    """)

    import json
    result = await db.execute(sql, {
        "embedding": json.dumps(query_embedding),
        "org_id": str(current_user.org_id),
        "limit": limit,
    })
    rows = result.fetchall()

    out = []
    for row in rows:
        causes = row.ranked_causes or []
        top_cause = causes[0].get("cause") if causes else None
        out.append(SimilarIncident(
            id=row.id,
            service_name=row.service_name,
            llm_summary=row.llm_summary,
            top_cause=top_cause,
            opened_at=row.opened_at,
            similarity_score=round(row.similarity_score, 3),
        ))
    return out
