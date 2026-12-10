import json
from typing import Any

import httpx
import pytest

from app.chat.schemas import AnswerOutput
from app.llm.client import LLMError, OpenRouterClient


def _client(handler, fallbacks=None, retries=2):  # type: ignore[no-untyped-def]
    sleeps: list[float] = []
    client = OpenRouterClient(
        api_key="k",
        base_url="https://example.test/api/v1",
        fallback_models=fallbacks or [],
        timeout_s=5,
        max_retries=retries,
        transport=httpx.MockTransport(handler),
        sleep=sleeps.append,
    )
    return client, sleeps


def _ok(text: str = "hi", model: str = "a/m") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "model": model,
            "choices": [{"message": {"content": text}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2},
        },
    )


def test_success_returns_text_and_usage() -> None:
    client, _ = _client(lambda r: _ok("hello"))
    res = client.complete(model="a/m", messages=[{"role": "user", "content": "x"}])
    assert (res.text, res.tokens_in, res.tokens_out) == ("hello", 3, 2)


def test_sends_strict_json_schema_and_auth_header() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers["authorization"]
        seen["body"] = request.read().decode()
        return _ok("{}")

    client, _ = _client(handler)
    client.complete(model="a/m", messages=[], json_schema={"type": "object"})
    assert seen["auth"] == "Bearer k"
    assert '"strict":true' in str(seen["body"]).replace(" ", "")


def test_retries_429_with_backoff_then_succeeds() -> None:
    calls = {"n": 0}

    def handler(_: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(429, json={"error": {"message": "slow down"}}) if calls["n"] < 3 else _ok()

    client, sleeps = _client(handler)
    assert client.complete(model="a/m", messages=[]).text == "hi"
    assert calls["n"] == 3 and sleeps == [1.0, 2.0]


def test_falls_back_to_next_model_when_primary_keeps_failing() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        model = request.read().decode()
        if "primary/x" in model:
            return httpx.Response(503, json={"error": {"message": "down"}})
        return _ok("from fallback", "fb/y")

    client, _ = _client(handler, fallbacks=["fb/y"], retries=1)
    res = client.complete(model="primary/x", messages=[])
    assert res.text == "from fallback" and res.model == "fb/y"


def test_bad_request_is_not_retried() -> None:
    calls = {"n": 0}

    def handler(_: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(400, json={"error": {"message": "bad schema"}})

    client, _ = _client(handler)
    with pytest.raises(LLMError) as exc:
        client.complete(model="a/m", messages=[])
    assert calls["n"] == 1 and exc.value.status_code == 400


def test_200_with_error_body_is_an_error_not_a_crash() -> None:
    client, _ = _client(lambda r: httpx.Response(200, json={"error": {"message": "upstream"}}), retries=0)
    with pytest.raises(LLMError, match="malformed"):
        client.complete(model="a/m", messages=[])


def test_all_models_failing_lists_each_failure() -> None:
    client, _ = _client(lambda r: httpx.Response(500, json={}), fallbacks=["b/b"], retries=0)
    with pytest.raises(LLMError, match="All models failed.*a/a.*b/b"):
        client.complete(model="a/a", messages=[])


def test_schema_is_made_strict_before_sending() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.read()))
        return _ok("{}")

    client, _ = _client(handler)
    client.complete(model="a/m", messages=[], json_schema=AnswerOutput.model_json_schema())

    schema = seen["response_format"]["json_schema"]["schema"]
    for node in [schema, schema["$defs"]["Citation"]]:
        assert node["additionalProperties"] is False
        assert sorted(node["required"]) == sorted(node["properties"])


def test_rejected_request_keeps_status_400_when_fallbacks_also_fail() -> None:
    reply = httpx.Response(400, json={"error": {"message": "bad schema"}})
    client, _ = _client(lambda r: reply, fallbacks=["b/b"])
    with pytest.raises(LLMError, match="All models failed") as exc:
        client.complete(model="a/a", messages=[])
    assert exc.value.status_code == 400
