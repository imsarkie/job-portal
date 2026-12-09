"""HTTP endpoint for hybrid search. Used by the Search screen now, by chat later."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.core.db import get_conn
from app.indexing.embeddings import Embedder, get_embedder
from app.retrieval.schemas import SearchRequest, SearchResponse
from app.retrieval.service import SearchParams, hybrid_search

router = APIRouter(prefix="/search", tags=["search"])


@router.post("", response_model=SearchResponse)
def search(
    body: SearchRequest,
    conn: Annotated[Any, Depends(get_conn)],
    embedder: Annotated[Embedder, Depends(get_embedder)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SearchResponse:
    params = SearchParams(
        top_k=body.top_k or settings.retrieval_top_k,
        candidates=settings.retrieval_candidates,
        min_similarity=settings.retrieval_min_similarity,
        rrf_k=settings.rrf_k,
    )
    hits, timings = hybrid_search(conn, embedder, body.query, body.filters, params)
    return SearchResponse(query=body.query, hits=hits, timings_ms=timings)
