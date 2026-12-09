"""Local text embeddings (fastembed / ONNX). Behind a Protocol so tests use a fake.

BGE is an asymmetric model: queries and passages are embedded differently (queries get an
instruction prefix). fastembed's `query_embed` / `passage_embed` handle that; mixing them up
silently hurts retrieval quality, so the two methods are kept separate here.
"""

from functools import lru_cache
from typing import Protocol

from app.core.config import get_settings
from app.core.errors import ConfigError

EMBED_DIM = 384  # must match vector(384) in migrations/003_chunks.sql


class Embedder(Protocol):
    model_name: str

    def embed_passages(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class FastEmbedder:
    def __init__(self, model_name: str, cache_dir: str) -> None:
        from fastembed import TextEmbedding  # heavy import: only when actually used

        self.model_name = model_name
        self._model = TextEmbedding(model_name=model_name, cache_dir=cache_dir)

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        vectors = [v.tolist() for v in self._model.passage_embed(texts)]
        _check_dim(vectors)
        return vectors

    def embed_query(self, text: str) -> list[float]:
        vectors: list[list[float]] = [v.tolist() for v in self._model.query_embed(text)]
        _check_dim(vectors)
        return vectors[0]


def _check_dim(vectors: list[list[float]]) -> None:
    if vectors and len(vectors[0]) != EMBED_DIM:
        raise ConfigError(
            f"Embedding model returns {len(vectors[0])} dims; the database expects {EMBED_DIM}."
        )


@lru_cache
def get_embedder() -> Embedder:
    """FastAPI dependency. Loads the model once (about a second); tests override this."""
    settings = get_settings()
    return FastEmbedder(settings.embed_model, settings.embed_cache_dir)
