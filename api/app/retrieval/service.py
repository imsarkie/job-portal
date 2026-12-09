"""Hybrid search: vector (meaning) + keyword (exact terms), fused with RRF.

    query -> embed -> vector top-N --floor--> \
                                               RRF -> top-k -> hits with "why" (ranks, similarity)
    query ------------> keyword top-N -------> /

The floor applies to vector results only: a weak semantic neighbour is noise, but an exact
keyword match is evidence by itself. If nothing clears either bar, the result is empty, which
later lets the chat say "not found in your documents" instead of answering from junk.
"""

import time
from dataclasses import dataclass
from uuid import UUID

from app.indexing.embeddings import Embedder
from app.retrieval import repository as search_repo
from app.retrieval.fusion import reciprocal_rank_fusion
from app.retrieval.schemas import SearchFilters, SearchHit


@dataclass(frozen=True)
class SearchParams:
    top_k: int
    candidates: int
    min_similarity: float
    rrf_k: int


def hybrid_search(
    conn: search_repo.Conn,
    embedder: Embedder,
    query: str,
    filters: SearchFilters,
    params: SearchParams,
) -> tuple[list[SearchHit], dict[str, int]]:
    timings: dict[str, int] = {}
    clock = time.perf_counter()

    def lap(name: str) -> None:
        nonlocal clock
        now = time.perf_counter()
        timings[name] = round((now - clock) * 1000)
        clock = now

    query_vector = embedder.embed_query(query)
    lap("embed")
    vector_rows = search_repo.vector_search(conn, query_vector, filters, params.candidates)
    lap("vector")
    keyword_rows = search_repo.keyword_search(conn, query, filters, params.candidates)
    lap("keyword")

    similarity = dict(vector_rows)
    vector_ids = [cid for cid, sim in vector_rows if sim >= params.min_similarity]
    keyword_ids = [cid for cid, _ in keyword_rows]
    fused = reciprocal_rank_fusion([vector_ids, keyword_ids], k=params.rrf_k)[: params.top_k]

    details = search_repo.fetch_chunks(conn, [cid for cid, _ in fused])
    vector_rank = _ranks(vector_ids)
    keyword_rank = _ranks(keyword_ids)
    hits = [
        SearchHit(
            **details[cid],
            score=score,
            similarity=similarity.get(cid),
            vector_rank=vector_rank.get(cid),
            keyword_rank=keyword_rank.get(cid),
        )
        for cid, score in fused
        if cid in details  # a chunk deleted mid-request is simply skipped
    ]
    lap("fuse")
    return hits, timings


def _ranks(ids: list[UUID]) -> dict[UUID, int]:
    return {cid: rank for rank, cid in enumerate(ids, start=1)}
