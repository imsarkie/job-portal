"""POST /search. Fake embedder => only keyword search can clear the similarity floor, which
isolates keyword behaviour. Tests marked `real_model` use BGE-small for semantic behaviour."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.support.samples import JOB_TEXT, RESUME_TEXT

SECOND_JOB = """Platform SRE at Initech

Requirements
- Terraform and AWS
- On-call experience
"""


def _upload(client: TestClient, kind: str, text: str) -> None:
    assert client.post("/documents", data={"kind": kind, "text": text}).status_code == 201


def _search(client: TestClient, query: str, **body: Any) -> dict[str, Any]:
    r = client.post("/search", json={"query": query, **body})
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


@pytest.fixture
def real_model(set_embedder):  # type: ignore[no-untyped-def]
    from app.indexing.embeddings import FastEmbedder

    try:
        set_embedder(FastEmbedder("BAAI/bge-small-en-v1.5", "/models"))
    except Exception:  # noqa: BLE001
        pytest.skip("embedding model unavailable")


# --- keyword behaviour (fake embedder) ----------------------------------------------------


def test_exact_term_is_found_by_keyword_search(client: TestClient) -> None:
    _upload(client, "job", JOB_TEXT)
    hits = _search(client, "Terraform")["hits"]
    assert [h["text"] for h in hits] == ["- Terraform"]
    assert hits[0]["keyword_rank"] == 1 and hits[0]["vector_rank"] is None
    assert hits[0]["section"] == "nice_to_have" and hits[0]["job_number"] == 1


def test_keyword_search_uses_or_and_ranks_more_matches_higher(client: TestClient) -> None:
    _upload(client, "job", JOB_TEXT)
    texts = [h["text"] for h in _search(client, "kubernetes experience in production")["hits"]]
    assert texts[0] == "- Kubernetes in production"  # matches two terms
    assert "- Experience with Kafka" in texts  # matches one: still returned (OR)


def test_stemming_matches_word_forms(client: TestClient) -> None:
    _upload(client, "job", JOB_TEXT)
    texts = [h["text"] for h in _search(client, "designing pipeline")["hits"]]
    assert "- Design streaming pipelines" in texts


def test_stopword_only_query_returns_nothing_not_an_error(client: TestClient) -> None:
    _upload(client, "job", JOB_TEXT)
    assert _search(client, "the and of")["hits"] == []


def test_filters_by_job_number_and_kind(client: TestClient) -> None:
    _upload(client, "resume", RESUME_TEXT)
    _upload(client, "job", JOB_TEXT)
    _upload(client, "job", SECOND_JOB)

    everywhere = _search(client, "Terraform")["hits"]
    assert {h["job_number"] for h in everywhere} == {1, 2}

    only_two = _search(client, "Terraform", filters={"job_numbers": [2]})["hits"]
    assert {h["job_number"] for h in only_two} == {2}

    resume_only = _search(client, "Kafka", filters={"kind": "resume"})["hits"]
    assert resume_only and all(h["kind"] == "resume" for h in resume_only)


def test_top_k_and_timings(client: TestClient) -> None:
    _upload(client, "resume", RESUME_TEXT)
    body = _search(client, "python kafka sql docker engineer", top_k=2)
    assert len(body["hits"]) <= 2
    assert set(body["timings_ms"]) == {"embed", "vector", "keyword", "fuse"}


@pytest.mark.parametrize(
    "body",
    [
        {"query": "   "},
        {"query": "x" * 501},
        {"query": "python", "top_k": 0},
        {"query": "python", "filters": {"job_numbers": [9]}},
        {"query": "python", "filters": {"kind": "cover_letter"}},
        {"query": "python", "unexpected": True},
    ],
)
def test_invalid_requests_are_422(client: TestClient, body: dict[str, Any]) -> None:
    assert client.post("/search", json=body).status_code == 422


# --- semantic + hybrid behaviour (real model) ---------------------------------------------


def test_semantic_match_without_shared_words(client: TestClient, real_model: None) -> None:
    _upload(client, "job", JOB_TEXT)
    hits = _search(client, "container orchestration", filters={"kind": "job"})["hits"]
    top = hits[0]
    assert top["text"] == "- Kubernetes in production"
    assert top["vector_rank"] == 1 and top["keyword_rank"] is None
    assert top["similarity"] >= 0.55


def test_unrelated_query_returns_nothing(client: TestClient, real_model: None) -> None:
    _upload(client, "resume", RESUME_TEXT)
    _upload(client, "job", JOB_TEXT)
    assert _search(client, "sourdough bread recipe")["hits"] == []


def test_chunk_found_by_both_methods_ranks_first(client: TestClient, real_model: None) -> None:
    _upload(client, "job", JOB_TEXT)
    top = _search(client, "Kafka streaming experience", filters={"kind": "job"})["hits"][0]
    assert top["text"] == "- Experience with Kafka"
    assert top["vector_rank"] is not None and top["keyword_rank"] is not None
