from functools import lru_cache

from app.config import get_settings
from app.llm.client import LLM
from app.llm.factory import build_llm


@lru_cache
def _cached_llm() -> LLM | None:
    return build_llm(get_settings())


def get_llm() -> LLM | None:
    """FastAPI dependency. None means no key/model configured; tests override this."""
    return _cached_llm()
