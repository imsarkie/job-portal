import pytest
from pydantic import BaseModel

from app.llm.client import LLMError
from app.llm.structured import StructuredOutputError, generate_structured
from tests.support.fakes import FakeLLM


class Out(BaseModel):
    name: str
    n: int


def _run(llm: FakeLLM, attempts: int = 2) -> Out:
    out, _ = generate_structured(
        llm, model="a/m", system="sys", user="u", schema=Out, repair_attempts=attempts
    )
    return out


def test_valid_json_first_try() -> None:
    assert _run(FakeLLM('{"name": "x", "n": 1}')) == Out(name="x", n=1)


def test_accepts_markdown_fenced_and_prose_wrapped_json() -> None:
    assert _run(FakeLLM('```json\n{"name": "x", "n": 1}\n```')).n == 1
    assert _run(FakeLLM('Sure! Here you go: {"name": "x", "n": 2} Hope it helps')).n == 2


def test_repair_loop_feeds_error_back_and_succeeds() -> None:
    llm = FakeLLM('{"name": "x", "n": "not a number"}', '{"name": "x", "n": 3}')
    assert _run(llm).n == 3
    repair_prompt = llm.calls[1]["messages"][-1]["content"]
    assert "invalid" in repair_prompt and "n" in repair_prompt


def test_gives_up_after_attempts() -> None:
    llm = FakeLLM("garbage")
    with pytest.raises(StructuredOutputError):
        _run(llm, attempts=2)
    assert len(llm.calls) == 3


def test_falls_back_to_prompt_only_when_schema_mode_rejected() -> None:
    llm = FakeLLM(LLMError("no response_format", 400), '{"name": "x", "n": 1}')
    assert _run(llm).n == 1
    assert llm.calls[0]["json_schema"] is not None and llm.calls[1]["json_schema"] is None


def test_non_400_errors_propagate() -> None:
    with pytest.raises(LLMError):
        _run(FakeLLM(LLMError("boom", 500)))


def test_schema_is_embedded_in_system_prompt() -> None:
    llm = FakeLLM('{"name": "x", "n": 1}')
    _run(llm)
    assert '"n"' in llm.calls[0]["messages"][0]["content"]
