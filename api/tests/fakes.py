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
