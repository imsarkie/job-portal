"""OpenRouter chat client. The only place that talks HTTP to an LLM.

Resilience: retries with backoff on 429/5xx/timeouts, then falls through to fallback models.
Free models are flaky, so this is a feature, not polish.
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

logger = logging.getLogger("llm")


class LLMError(Exception):
    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class LLMResult:
    text: str
    model: str  # the model that actually answered (may be a fallback)
    tokens_in: int
    tokens_out: int
    latency_ms: int


class LLM(Protocol):
    """What the rest of the app depends on. Tests provide a fake."""

    def complete(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.0,
    ) -> LLMResult: ...


_RETRYABLE = {408, 429, 500, 502, 503, 504}


class OpenRouterClient:
    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        fallback_models: list[str],
        timeout_s: float,
        max_retries: int,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._http = httpx.Client(
            base_url=base_url,
            timeout=timeout_s,
            headers={"Authorization": f"Bearer {api_key}"},
            transport=transport,
        )
        self._fallbacks = fallback_models
        self._max_retries = max_retries
        self._sleep = sleep

    def complete(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.0,
    ) -> LLMResult:
        errors: list[str] = []
        rejected = False
        for candidate in [model, *[m for m in self._fallbacks if m != model]]:
            try:
                return self._call_with_retries(candidate, messages, json_schema, temperature)
            except LLMError as exc:
                config_error = exc.status_code in (400, 401, 403)
                if config_error and candidate == model and not self._fallbacks:
                    raise  # our request or key is wrong; nothing to fall back to
                rejected = rejected or exc.status_code == 400
                errors.append(f"{candidate}: {exc}")
                logger.warning("llm model failed, trying next", extra={"model": candidate})
        # Keep a 400 visible: the caller reacts to it by retrying without schema mode.
        raise LLMError("All models failed: " + "; ".join(errors), 400 if rejected else None)

    def _call_with_retries(
        self,
        model: str,
        messages: list[dict[str, str]],
        json_schema: dict[str, Any] | None,
        temperature: float,
    ) -> LLMResult:
        body: dict[str, Any] = {"model": model, "messages": messages, "temperature": temperature}
        if json_schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "output", "strict": True, "schema": _strict(json_schema)},
            }
        last: LLMError | None = None
        for attempt in range(self._max_retries + 1):
            started = time.monotonic()
            try:
                resp = self._http.post("/chat/completions", json=body)
            except httpx.TimeoutException:
                last = LLMError("timeout")
            except httpx.HTTPError as exc:
                last = LLMError(f"network error: {type(exc).__name__}")
            else:
                if resp.status_code == 200:
                    result = self._parse(resp, model, started)
                    logger.info(
                        "llm call",
                        extra={"model": result.model, "attempt": attempt + 1,
                               "latency_ms": result.latency_ms, "tokens_in": result.tokens_in,
                               "tokens_out": result.tokens_out,
                               "schema_mode": json_schema is not None},
                    )
                    return result
                last = LLMError(_error_message(resp), resp.status_code)
                if resp.status_code not in _RETRYABLE:
                    logger.warning(
                        "llm error", extra={"model": model, "status": resp.status_code}
                    )
                    raise last
            logger.warning(
                "llm retryable failure",
                extra={"model": model, "attempt": attempt + 1, "status": last.status_code,
                       "error": str(last)[:80] if last.status_code is None else None},
            )
            if attempt < self._max_retries:
                self._sleep(min(2.0**attempt, 8.0))
        assert last is not None
        raise last

    @staticmethod
    def _parse(resp: httpx.Response, model: str, started: float) -> LLMResult:
        data = resp.json()
        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            # OpenRouter can return 200 with an error body when an upstream provider fails.
            raise LLMError(f"malformed response: {str(data)[:200]}", 502) from exc
        usage = data.get("usage") or {}
        return LLMResult(
            text=text,
            model=data.get("model", model),
            tokens_in=int(usage.get("prompt_tokens", 0)),
            tokens_out=int(usage.get("completion_tokens", 0)),
            latency_ms=int((time.monotonic() - started) * 1000),
        )


def _strict(node: Any) -> Any:
    """Copy of a JSON Schema that meets strict mode: objects are closed, every field required."""
    if isinstance(node, list):
        return [_strict(item) for item in node]
    if not isinstance(node, dict):
        return node
    out = {key: _strict(value) for key, value in node.items()}
    if out.get("type") == "object" and "properties" in out:
        out["additionalProperties"] = False
        out["required"] = list(out["properties"])
    return out


def _error_message(resp: httpx.Response) -> str:
    try:
        return str(resp.json().get("error", {}).get("message", resp.text))[:300]
    except ValueError:
        return resp.text[:300]
