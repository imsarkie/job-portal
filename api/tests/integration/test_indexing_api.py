"""Upload -> chunks + vectors in pgvector. Uses the fake embedder unless stated."""

import psycopg
from fastapi.testclient import TestClient

from app.core.config import get_settings
from tests.support.fakes import FakeEmbedder
from tests.support.samples import JOB_TEXT, RESUME_TEXT


def _upload(client: TestClient, kind: str, text: str) -> str:
    r = client.post("/documents", data={"kind": kind, "text": text})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def _db() -> psycopg.Connection:  # type: ignore[type-arg]
    return psycopg.connect(get_settings().database_url)


def test_upload_indexes_without_any_llm(client: TestClient) -> None:
    doc = _upload(client, "job", JOB_TEXT)
    assert client.get(f"/documents/{doc}").json()["status"] == "ready"

    chunks = client.get(f"/documents/{doc}/chunks").json()
    reqs = [c for c in chunks if c["section"] == "requirements"]
    assert len(reqs) == 3
    assert reqs[0]["embed_text"].startswith("Job #1: Data Platform Engineer at Globex › Requirements")
    assert all(c["embed_model"] == "fake-embedder" for c in chunks)


def test_vectors_are_stored_with_the_right_dimension(client: TestClient) -> None:
    doc = _upload(client, "resume", RESUME_TEXT)
    with _db() as conn:
        dims = conn.execute(
            "SELECT DISTINCT vector_dims(embedding) FROM chunks WHERE document_id=%s", (doc,)
        ).fetchall()
    assert dims == [(384,)]


def test_keyword_index_is_populated(client: TestClient) -> None:
    doc = _upload(client, "job", JOB_TEXT)
    with _db() as conn:
        hits = conn.execute(
            "SELECT text FROM chunks WHERE document_id=%s AND tsv @@ plainto_tsquery('english', 'kubernetes')",
            (doc,),
        ).fetchall()
    assert hits == [("- Kubernetes in production",)]


def test_reprocess_replaces_chunks_instead_of_duplicating(client: TestClient) -> None:
    doc = _upload(client, "job", JOB_TEXT)
    before = len(client.get(f"/documents/{doc}/chunks").json())
    client.post(f"/documents/{doc}/process")
    assert len(client.get(f"/documents/{doc}/chunks").json()) == before


def test_deleting_a_document_deletes_its_chunks(client: TestClient) -> None:
    doc = _upload(client, "job", JOB_TEXT)
    client.delete(f"/documents/{doc}")
    with _db() as conn:
        left = conn.execute("SELECT count(*) FROM chunks WHERE document_id=%s", (doc,)).fetchone()
    assert left == (0,)
    assert client.get(f"/documents/{doc}/chunks").status_code == 404


def test_embedder_failure_marks_document_failed(client: TestClient, set_embedder) -> None:  # type: ignore[no-untyped-def]
    set_embedder(FakeEmbedder(fail=True))
    doc = _upload(client, "job", JOB_TEXT)
    detail = client.get(f"/documents/{doc}").json()
    assert detail["status"] == "failed" and detail["error"].startswith("Indexing failed")


def test_contact_details_never_reach_the_index(client: TestClient) -> None:
    doc = _upload(client, "resume", RESUME_TEXT)
    with _db() as conn:
        rows = conn.execute(
            "SELECT embed_text FROM chunks WHERE document_id=%s", (doc,)
        ).fetchall()
    assert rows and not any("jane@example.com" in r[0] for r in rows)


def test_real_model_ranks_the_semantically_closest_chunk_first(client: TestClient, set_embedder) -> None:  # type: ignore[no-untyped-def]
    from app.indexing.embeddings import FastEmbedder

    try:
        real = FastEmbedder("BAAI/bge-small-en-v1.5", "/models")
    except Exception:  # noqa: BLE001
        import pytest

        pytest.skip("embedding model unavailable")
    set_embedder(real)
    doc = _upload(client, "job", JOB_TEXT)
    query = "[" + ",".join(str(x) for x in real.embed_query("container orchestration")) + "]"
    with _db() as conn:
        top = conn.execute(
            "SELECT text FROM chunks WHERE document_id=%s ORDER BY embedding <=> %s::vector LIMIT 1",
            (doc, query),
        ).fetchone()
    assert top == ("- Kubernetes in production",)
