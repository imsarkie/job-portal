from collections.abc import Callable
from typing import Any

from app.llm.client import LLMError, LLMResult


class FakeLLM:
    """Replays scripted replies (str = model text, LLMError = raised). Records calls."""

    def __init__(self, *replies: str | LLMError) -> None:
        self._replies = list(replies)
        self.calls: list[dict[str, Any]] = []

    def complete(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.0,
    ) -> LLMResult:
        self.calls.append({"model": model, "messages": messages, "json_schema": json_schema})
        reply = self._replies.pop(0) if len(self._replies) > 1 else self._replies[0]
        if isinstance(reply, LLMError):
            raise reply
        return LLMResult(text=reply, model=model, tokens_in=1, tokens_out=1, latency_ms=1)


class FakeEmbedder:
    """Deterministic 384-dim vectors from a hash: same text -> same vector, no model load."""

    model_name = "fake-embedder"

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.passage_batches: list[list[str]] = []

    def _vec(self, text: str) -> list[float]:
        import hashlib
        import math

        raw = hashlib.sha256(text.encode()).digest() * 12  # 384 bytes
        v = [b / 255 - 0.5 for b in raw[:384]]
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        if self.fail:
            raise RuntimeError("model file missing")
        self.passage_batches.append(texts)
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


class ScriptedLLM:
    """Answers via a function of (system prompt, user message): lets one fake play several
    roles (extractor, judge) in an end-to-end test. Records calls."""

    def __init__(self, handler: Callable[[str, str], str]) -> None:
        self._handler = handler
        self.calls: list[dict[str, Any]] = []

    def complete(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.0,
    ) -> LLMResult:
        self.calls.append({"model": model, "messages": messages})
        text = self._handler(messages[0]["content"], messages[-1]["content"])
        return LLMResult(text=text, model=model, tokens_in=1, tokens_out=1, latency_ms=1)
