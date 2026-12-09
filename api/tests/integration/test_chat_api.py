"""Chat turns end to end, with a scripted LLM as router and answerer.

The fake embedder means only keyword search finds excerpts, so retrieval is predictable.
"""

import json
import re
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.chat.service import CHITCHAT, NOT_FOUND, OFF_TOPIC
from app.core.config import get_settings
from app.llm.client import LLMError
from tests.support.fakes import ScriptedLLM
from tests.support.samples import JOB_TEXT, RESUME_TEXT
from tests.support.scripted import make_llm

SECOND_JOB = """Platform SRE at Initech

Requirements
- Terraform and AWS
- Kafka operations
"""


# --- scripted roles ------------------------------------------------------------------------


def _message(user: str) -> str:
    return user.split("MESSAGE:\n", 1)[1].rsplit("\n</document>", 1)[0]


def route_as(intent: str, job_numbers: list[int] | None = None, query: str | None = None) -> Callable[[str], str]:
    def route(user: str) -> str:
        return json.dumps({"intent": intent, "job_numbers": job_numbers or [],
                           "search_query": query or _message(user)})
    return route


def cite(term: str, claim: str = "Here is what I found") -> Callable[[str], str]:
    """Answer citing the first excerpt line containing `term`, quoted exactly."""
    def answer(user: str) -> str:
        ref = None
        for line in user.splitlines():
            header = re.match(r"^\[(E\d+)\] ", line)
            if header:
                ref = header.group(1)
            elif ref and term.lower() in line.lower():
                quote = line.strip().lstrip("- ")
                return json.dumps({"answer": f"{claim} [{ref}].",
                                   "citations": [{"source": ref, "quote": quote}]})
        return json.dumps({"answer": "Not in the documents.", "citations": []})
    return answer


def calls_to(llm: ScriptedLLM, prompt_start: str) -> list[dict[str, Any]]:
    return [c for c in llm.calls if c["messages"][0]["content"].startswith(prompt_start)]


# --- fixtures ------------------------------------------------------------------------------


@pytest.fixture
def chat_llm(set_llm, monkeypatch):  # type: ignore[no-untyped-def]
    for var in ("EXTRACT_MODEL", "JUDGE_MODEL", "ROUTER_MODEL", "ANSWER_MODEL"):
        monkeypatch.setenv(var, f"vendor/{var.lower()}:free")
    get_settings.cache_clear()

    def _on(route: Callable[[str], str], answer: Callable[[str], str] | None = None) -> ScriptedLLM:
        llm = make_llm(route=route, answer=answer or cite("kafka"))
        set_llm(llm)
        return llm

    return _on


def _upload(client: TestClient, kind: str, text: str) -> str:
    r = client.post("/documents", data={"kind": kind, "text": text})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def _conversation(client: TestClient) -> str:
    r = client.post("/conversations")
    assert r.status_code == 201
    return str(r.json()["id"])


def _ask(client: TestClient, conversation: str, content: str) -> dict[str, Any]:
    r = client.post(f"/conversations/{conversation}/messages", json={"content": content})
    assert r.status_code == 200, r.text
    return r.json()["assistant"]  # type: ignore[no-any-return]


@pytest.fixture
def docs(client: TestClient) -> None:
    """Resume + job, uploaded with no LLM (indexed only), before chat LLM is switched on."""
    _upload(client, "resume", RESUME_TEXT)
    _upload(client, "job", JOB_TEXT)


# --- conversations -------------------------------------------------------------------------


def test_conversation_lifecycle(client: TestClient) -> None:
    conv = _conversation(client)
    assert client.get(f"/conversations/{conv}").json()["messages"] == []
    assert [c["id"] for c in client.get("/conversations").json()] == [conv]
    assert client.delete(f"/conversations/{conv}").status_code == 204
    assert client.get(f"/conversations/{conv}").status_code == 404
    assert client.delete(f"/conversations/{conv}").status_code == 404


def test_request_validation_and_preconditions(client: TestClient, chat_llm) -> None:  # type: ignore[no-untyped-def]
    conv = _conversation(client)
    post = lambda body: client.post(f"/conversations/{conv}/messages", json=body)  # noqa: E731
    assert post({"content": "hi"}).status_code == 503  # no LLM configured yet
    chat_llm(route_as("chitchat"))
    assert post({"content": "   "}).status_code == 422
    assert post({"content": "x" * 1001}).status_code == 422
    assert post({"content": "hi", "extra": 1}).status_code == 422
    missing = "00000000-0000-0000-0000-000000000000"
    r = client.post(f"/conversations/{missing}/messages", json={"content": "hi"})
    assert r.status_code == 404


# --- a grounded answer ---------------------------------------------------------------------


def test_answer_cites_verified_excerpts_and_records_a_trace(client: TestClient, docs, chat_llm) -> None:  # type: ignore[no-untyped-def]
    llm = chat_llm(route_as("document", query="Kafka experience"), cite("kafka", "You led a Kafka migration"))
    conv = _conversation(client)
    reply = _ask(client, conv, "Have I worked with Kafka?")

    assert re.fullmatch(r"You led a Kafka migration \[E\d+\]\.", reply["content"])
    assert reply["grounded"] is True
    [citation] = reply["citations"]
    assert "kafka" in citation["quote"].lower() and citation["document_title"]
    trace = reply["trace"]
    assert trace["route"] == {"intent": "document", "job_numbers": [], "search_query": "Kafka experience",
                              "fallback": False, "prompt_version": "route_query.v1"}
    assert {r["source"].split(" ")[0] for r in trace["retrieved"]} == {"Job", "Resume"}
    assert [c["step"] for c in trace["llm_calls"]] == ["route", "answer"]
    assert set(trace["timings_ms"]) == {"route", "retrieve", "answer", "total"}
    # The answer model saw the excerpts as data, with the rewritten query used for retrieval.
    [answer_call] = calls_to(llm, "You are a career assistant")
    assert answer_call["messages"][-1]["content"].startswith("<document>\nEXCERPTS:")

    detail = client.get(f"/conversations/{conv}").json()
    assert detail["title"] == "Have I worked with Kafka?"
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]


def test_invented_citation_is_removed_and_answer_flagged(client: TestClient, docs, chat_llm) -> None:  # type: ignore[no-untyped-def]
    def liar(user: str) -> str:
        return json.dumps({"answer": "You are a Kubernetes expert [E1].",
                           "citations": [{"source": "E1", "quote": "Ran Kubernetes at scale for 10 years"}]})

    chat_llm(route_as("document", query="Kafka"), liar)
    reply = _ask(client, _conversation(client), "Do I know Kubernetes?")
    assert reply["content"] == "You are a Kubernetes expert."
    assert reply["citations"] == [] and reply["grounded"] is False
    assert reply["trace"]["rejected_citations"] == 1


# --- short-circuits: no answer call --------------------------------------------------------


@pytest.mark.parametrize(("intent", "reply"), [("off_topic", OFF_TOPIC), ("chitchat", CHITCHAT)])
def test_off_topic_and_chitchat_get_fixed_replies(client: TestClient, docs, chat_llm, intent: str, reply: str) -> None:  # type: ignore[no-untyped-def]
    llm = chat_llm(route_as(intent))
    answer = _ask(client, _conversation(client), "Give me a sourdough recipe")
    assert answer["content"] == reply and answer["grounded"] is None
    assert calls_to(llm, "You are a career assistant") == []


def test_nothing_retrieved_means_no_guessing(client: TestClient, docs, chat_llm) -> None:  # type: ignore[no-untyped-def]
    llm = chat_llm(route_as("document", query="quantum chromodynamics"))
    answer = _ask(client, _conversation(client), "What about quantum chromodynamics?")
    assert answer["content"] == NOT_FOUND
    assert calls_to(llm, "You are a career assistant") == []


# --- routing ---------------------------------------------------------------------------------


def test_router_failure_falls_back_to_a_document_search(client: TestClient, docs, chat_llm) -> None:  # type: ignore[no-untyped-def]
    chat_llm(lambda user: "not json at all")
    reply = _ask(client, _conversation(client), "Kafka?")
    assert reply["trace"]["route"]["fallback"] is True
    assert reply["trace"]["route"]["search_query"] == "Kafka?"
    assert reply["grounded"] is True


def test_router_failure_on_a_follow_up_searches_with_the_previous_question(client: TestClient, docs, chat_llm) -> None:  # type: ignore[no-untyped-def]
    chat_llm(lambda user: "not json at all")
    conv = _conversation(client)
    _ask(client, conv, "Kafka experience?")
    route = _ask(client, conv, "and what about there?")["trace"]["route"]
    assert route["search_query"] == "Kafka experience? and what about there?"


def test_job_scope_filters_job_excerpts(client: TestClient, docs, chat_llm) -> None:  # type: ignore[no-untyped-def]
    _upload(client, "job", SECOND_JOB)
    chat_llm(route_as("document", job_numbers=[2], query="Kafka"))
    retrieved = _ask(client, _conversation(client), "Kafka in the Initech role?")["trace"]["retrieved"]
    jobs = {r["source"].split(" (")[0] for r in retrieved if r["source"].startswith("Job")}
    assert jobs == {"Job #2"}


def test_explicit_job_mention_is_applied_and_unknown_slots_ignored(client: TestClient, docs, chat_llm) -> None:  # type: ignore[no-untyped-def]
    chat_llm(route_as("document", job_numbers=[4], query="Kafka"))
    route = _ask(client, _conversation(client), "Kafka in job 1?")["trace"]["route"]
    assert route["job_numbers"] == [1]  # 4 does not exist; "job 1" is resolved in code


def test_history_reaches_the_router_on_the_next_turn(client: TestClient, docs, chat_llm) -> None:  # type: ignore[no-untyped-def]
    llm = chat_llm(route_as("document", query="Kafka"))
    conv = _conversation(client)
    _ask(client, conv, "Tell me about Kafka in my resume")
    _ask(client, conv, "And in the job?")
    second_route = calls_to(llm, "You route messages")[-1]["messages"][-1]["content"]
    assert "User: Tell me about Kafka in my resume" in second_route
    assert "Assistant: Here is what I found" in second_route


# --- fit results -----------------------------------------------------------------------------


def test_fit_questions_use_stored_scores(client: TestClient, chat_llm) -> None:  # type: ignore[no-untyped-def]
    llm = chat_llm(route_as("fit", query="best fit"), lambda user: json.dumps(
        {"answer": "Job #1 scores 60/100.", "citations": []}))
    _upload(client, "resume", RESUME_TEXT)
    job = _upload(client, "job", JOB_TEXT)  # extracted by the scripted LLM
    _upload(client, "job", SECOND_JOB)
    client.post(f"/jobs/{job}/analysis")

    reply = _ask(client, _conversation(client), "Which job fits me best?")
    context = calls_to(llm, "You are a career assistant")[0]["messages"][-1]["content"]
    assert "Job #1 (Data Platform Engineer at Globex): fit score 60/100" in context
    assert "  - [must] Kubernetes in production: missing" in context
    assert "Job #2 (Platform SRE at Initech): not analysed yet" in context
    assert reply["grounded"] is True  # scores come from the app, not the model
    assert reply["trace"]["fit_jobs"] == [1, 2]


# --- failures ----------------------------------------------------------------------------------


def test_answer_failure_is_502_and_stores_nothing(client: TestClient, docs, chat_llm) -> None:  # type: ignore[no-untyped-def]
    def broken(user: str) -> str:
        raise LLMError("provider down", status_code=503)

    chat_llm(route_as("document", query="Kafka"), broken)
    conv = _conversation(client)
    r = client.post(f"/conversations/{conv}/messages", json={"content": "Kafka?"})
    assert r.status_code == 502 and "retry" in r.json()["detail"]
    assert client.get(f"/conversations/{conv}").json()["messages"] == []
