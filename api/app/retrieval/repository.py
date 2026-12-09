"""SQL for retrieval: vector search, keyword search, and fetching chunk details."""

from typing import Any
from uuid import UUID

import psycopg

from app.indexing.repository import vector_literal
from app.retrieval.schemas import SearchFilters

Conn = psycopg.Connection[dict[str, Any]]


def _where(filters: SearchFilters) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if filters.kind is not None:
        clauses.append("d.kind = %s")
        params.append(filters.kind)
    if filters.job_numbers:
        clauses.append("d.job_number = ANY(%s)")
        params.append(filters.job_numbers)
    return "".join(f" AND {c}" for c in clauses), params


def vector_search(
    conn: Conn, query_vector: list[float], filters: SearchFilters, limit: int
) -> list[tuple[UUID, float]]:
    """(chunk_id, cosine similarity), best first."""
    where, params = _where(filters)
    vec = vector_literal(query_vector)
    with conn.transaction():
        # pgvector >= 0.8: keep scanning the HNSW graph until `limit` rows pass the filters.
        # Without this, a filter like "Job #2 only" can silently return fewer results.
        conn.execute("SET LOCAL hnsw.iterative_scan = 'relaxed_order'")
        rows = conn.execute(
            f"""SELECT c.id, 1 - (c.embedding <=> %s::vector) AS similarity
                FROM chunks c JOIN documents d ON d.id = c.document_id
                WHERE TRUE{where}
                ORDER BY c.embedding <=> %s::vector
                LIMIT %s""",
            [vec, *params, vec, limit],
        ).fetchall()
    # relaxed_order may return slightly out of order: re-sort on the exact score.
    return sorted(((r["id"], float(r["similarity"])) for r in rows), key=lambda p: -p[1])


def keyword_search(
    conn: Conn, query: str, filters: SearchFilters, limit: int
) -> list[tuple[UUID, float]]:
    """(chunk_id, ts_rank_cd), best first.

    plainto_tsquery ANDs every word, which is too strict for questions ("kubernetes experience
    in production" would need all three). Its lexemes are re-joined with OR; ts_rank_cd then
    ranks chunks matching more of them higher. Stemming and stopwords come from 'english'.
    """
    where, params = _where(filters)
    rows = conn.execute(
        f"""WITH q AS (
                SELECT to_tsquery('english',
                    replace(plainto_tsquery('english', %s)::text, ' & ', ' | ')) AS query
            )
            SELECT c.id, ts_rank_cd(c.tsv, q.query) AS rank
            FROM chunks c JOIN documents d ON d.id = c.document_id, q
            WHERE c.tsv @@ q.query{where}
            ORDER BY rank DESC, c.position
            LIMIT %s""",
        [query, *params, limit],
    ).fetchall()
    return [(r["id"], float(r["rank"])) for r in rows]


def fetch_chunks(conn: Conn, chunk_ids: list[UUID]) -> dict[UUID, dict[str, Any]]:
    if not chunk_ids:
        return {}
    rows = conn.execute(
        """SELECT c.id AS chunk_id, c.document_id, d.title AS document_title, d.kind,
                  d.job_number, c.section, c.heading, c.text,
                  c.start_offset AS start, c.end_offset AS "end"
           FROM chunks c JOIN documents d ON d.id = c.document_id
           WHERE c.id = ANY(%s)""",
        (chunk_ids,),
    ).fetchall()
    return {r["chunk_id"]: r for r in rows}
