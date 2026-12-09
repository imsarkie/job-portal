"""Index one document: sections -> chunks -> embeddings -> pgvector. Idempotent (replaces)."""

from typing import Any
from uuid import UUID

from app.indexing import repository as chunk_repo
from app.indexing.chunking import chunk_document
from app.indexing.embeddings import Embedder
from app.ingestion.sections import sectionize


def index_document(conn: chunk_repo.Conn, doc: dict[str, Any], embedder: Embedder) -> int:
    """Returns the number of chunks written. `doc` is a row from documents.repository.get."""
    chunks = chunk_document(
        doc["text"],
        doc["kind"],
        sectionize(doc["text"], doc["kind"]),
        title=doc["title"],
        job_number=doc["job_number"],
    )
    vectors = embedder.embed_passages([c.embed_text for c in chunks]) if chunks else []
    chunk_repo.replace_chunks(conn, UUID(str(doc["id"])), chunks, vectors, embedder.model_name)
    return len(chunks)
