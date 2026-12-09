"""SQL for the `chunks` table (vectors + generated full-text column)."""

from typing import Any
from uuid import UUID

import psycopg

from app.indexing.chunking import Chunk

Conn = psycopg.Connection[dict[str, Any]]


def _vector_literal(vector: list[float]) -> str:
    """pgvector accepts '[x,y,...]'; avoids a client-side pgvector dependency."""
    return "[" + ",".join(f"{x:.7g}" for x in vector) + "]"


def replace_chunks(
    conn: Conn, doc_id: UUID, chunks: list[Chunk], vectors: list[list[float]], model: str
) -> None:
    if len(chunks) != len(vectors):
        raise ValueError("one vector per chunk expected")
    conn.execute("DELETE FROM chunks WHERE document_id=%s", (doc_id,))
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO chunks (document_id, position, section, heading, text, embed_text,
                   start_offset, end_offset, embedding, embed_model)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s::vector,%s)""",
            [
                (doc_id, c.position, c.section, c.heading, c.text, c.embed_text, c.start, c.end,
                 _vector_literal(v), model)
                for c, v in zip(chunks, vectors, strict=True)
            ],
        )


def list_chunks(conn: Conn, doc_id: UUID) -> list[dict[str, Any]]:
    return conn.execute(
        """SELECT id, position, section, heading, text, embed_text,
                  start_offset AS start, end_offset AS "end", embed_model
           FROM chunks WHERE document_id=%s ORDER BY position""",
        (doc_id,),
    ).fetchall()
