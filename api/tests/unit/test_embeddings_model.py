"""Sanity checks against the real local model (baked into the Docker image, ~1s to load).

Not a quality benchmark (that is the eval harness): just proof that the model is wired up,
asymmetric query/passage embedding is used, and semantics beat word overlap.
"""

import math

import pytest

from app.indexing.embeddings import EMBED_DIM, FastEmbedder

fastembed = pytest.importorskip("fastembed")


@pytest.fixture(scope="module")
def embedder() -> FastEmbedder:
    try:
        return FastEmbedder("BAAI/bge-small-en-v1.5", "/models")
    except Exception as exc:  # model not available outside the image
        pytest.skip(f"embedding model unavailable: {exc}")


def _cos(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


def test_dimensions_match_the_database(embedder: FastEmbedder) -> None:
    assert len(embedder.embed_query("hello")) == EMBED_DIM
    assert all(len(v) == EMBED_DIM for v in embedder.embed_passages(["a", "b"]))


def test_semantic_match_beats_unrelated_text(embedder: FastEmbedder) -> None:
    query = embedder.embed_query("container orchestration experience")
    k8s, bread = embedder.embed_passages(
        ["- Ran Kubernetes clusters in production", "- Baked sourdough bread for the team"]
    )
    assert _cos(query, k8s) > _cos(query, bread) + 0.1
