"""One chat turn:

    message -> input guard (injection / prompt extraction: fixed reply, no LLM call)
            -> route + rewrite -> (off-topic / chitchat: fixed reply)
            -> retrieve job + resume excerpts, load fit results
            -> (nothing found: fixed reply, no guessing)
            -> answer with [E#] citations -> check citations -> output guard -> store

Both messages are stored only after a successful answer, so a failed turn leaves no
half-finished exchange in the history and the user can simply retry.
"""

import logging
import time
from dataclasses import asdict
from typing import Any
from uuid import UUID

from app.analysis import repository as analysis_repo
from app.chat import answer as answer_step
from app.chat import repository as chat_repo
from app.chat import routing as routing_step
from app.chat.answer import ANSWER_PROMPT_VERSION, answer_question
from app.chat.context import Excerpt, FitResult, history_text, number_excerpts, source_label
from app.chat.routing import ROUTE_PROMPT_VERSION, Route, route_message
from app.core.config import Settings
from app.core.errors import PreconditionFailed
from app.documents import repository as docs_repo
from app.guardrails.injection import check_message
from app.guardrails.output import REFUSAL, check_output
from app.indexing.embeddings import Embedder
from app.llm.client import LLM, LLMError, LLMResult
from app.llm.structured import StructuredOutputError
from app.retrieval.schemas import SearchFilters
from app.retrieval.service import SearchParams, hybrid_search

logger = logging.getLogger("chat")

OFF_TOPIC = (
    "I can only help with your resume and the job postings you've added: how well you fit, "
    "the gaps to close, how to present your experience, and interview preparation."
)
CHITCHAT = (
    "Hi! Ask me which job fits you best, what your gaps are for a specific job, or to help "
    "you prepare for an interview."
)
NOT_FOUND = (
    "I couldn't find anything about that in your resume or job postings, so I won't guess. "
    "Try rephrasing, or check that the right documents are uploaded and processed."
)


class AnswerFailed(Exception):
    """The answer model failed; nothing was stored."""


def router_model(settings: Settings) -> str:
    return settings.validate_model_slug(settings.router_model or settings.extract_model)


def answer_model(settings: Settings) -> str:
    return settings.validate_model_slug(settings.answer_model or settings.extract_model)


def ask(
    conn: chat_repo.Conn,
    conversation_id: UUID,
    question: str,
    *,
    llm: LLM | None,
    embedder: Embedder,
    settings: Settings,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if chat_repo.get_conversation(conn, conversation_id) is None:
        raise PreconditionFailed("Conversation not found.", 404)

    started = time.perf_counter()
    timings: dict[str, int] = {}
    guard = check_message(question)
    question = guard.text  # normalised: invisible characters removed
    if guard.blocked:  # deterministic, before (and without) any LLM call
        trace: dict[str, Any] = {"guardrails": [f"input_blocked:{guard.reason}"], "llm_calls": []}
        return _store(conn, conversation_id, question, REFUSAL, [], None, trace, timings, started)

    if llm is None:
        raise PreconditionFailed(
            "Chat needs an LLM: set OPENROUTER_API_KEY and ANSWER_MODEL.", 503
        )

    def lap(name: str, since: float) -> float:
        now = time.perf_counter()
        timings[name] = round((now - since) * 1000)
        return now

    turns = chat_repo.recent_turns(conn, conversation_id, settings.chat_history_messages)
    history = history_text(
        turns, max_messages=settings.chat_history_messages, max_chars=settings.chat_history_chars
    )
    previous_question = next((text for role, text in reversed(turns) if role == "user"), None)
    jobs = {
        d["job_number"]: d["title"]
        for d in docs_repo.list_all(conn)
        if d["kind"] == "job" and d["status"] == "ready"
    }
    route = route_message(
        llm,
        model=router_model(settings),
        message=question,
        history=history,
        jobs=jobs,
        previous_question=previous_question,
    )
    clock = lap("route", started)
    trace = {
        "guardrails": [],
        "route": {
            "intent": route.intent,
            "job_numbers": route.job_numbers,
            "search_query": route.search_query,
            "fallback": route.fallback,
            "prompt_version": ROUTE_PROMPT_VERSION,
        },
        "llm_calls": [_call("route", route.llm)] if route.llm else [],
    }

    if route.intent in ("off_topic", "chitchat"):
        reply = OFF_TOPIC if route.intent == "off_topic" else CHITCHAT
        return _store(conn, conversation_id, question, reply, [], None, trace, timings, started)

    excerpts = _retrieve(conn, embedder, route, settings)
    # Always included (small, computed by the app): if the router misclassifies a fit question,
    # the model must still not claim a job is unanalysed when it has a score.
    fit = _fit_results(conn, route, jobs)
    clock = lap("retrieve", clock)
    trace["retrieved"] = [
        {"ref": e.ref, "chunk_id": str(e.hit.chunk_id), "source": source_label(e.hit),
         "similarity": e.hit.similarity, "keyword_rank": e.hit.keyword_rank}
        for e in excerpts
    ]
    trace["fit_jobs"] = [f.job_number for f in fit]

    if not excerpts and not any(f.score is not None for f in fit):
        return _store(conn, conversation_id, question, NOT_FOUND, [], None, trace, timings, started)

    try:
        answer = answer_question(
            llm,
            model=answer_model(settings),
            question=question,
            history=history,
            excerpts=excerpts,
            fit=fit,
            repair_attempts=settings.structured_repair_attempts,
        )
    except (LLMError, StructuredOutputError) as exc:
        logger.warning(
            "chat answer failed",
            extra={"conversation_id": str(conversation_id), "error_type": type(exc).__name__},
        )
        raise AnswerFailed(str(exc)) from exc
    lap("answer", clock)

    trace["llm_calls"].append(_call("answer", answer.llm, ANSWER_PROMPT_VERSION))
    trace["rejected_citations"] = answer.check.rejected

    output = check_output(answer.check.text, protected=_protected_prompts())
    trace["guardrails"] += output.events
    if "prompt_leak" in output.events:
        return _store(
            conn, conversation_id, question, output.text, [], None, trace, timings, started
        )

    by_ref = {e.ref: e for e in excerpts}
    citations = [
        {"ref": c.ref, "quote": c.quote, **_source(by_ref[c.ref])}
        for c in answer.check.citations
    ]
    # Grounded: at least one verified quote, or (for fit questions) scores from the app.
    grounded = bool(citations) or (route.intent == "fit" and any(f.score is not None for f in fit))
    return _store(
        conn, conversation_id, question, output.text, citations, grounded, trace, timings, started
    )


def _protected_prompts() -> list[str]:
    return [answer_step.PROMPT_PATH.read_text(), routing_step.PROMPT_PATH.read_text()]


def _retrieve(
    conn: chat_repo.Conn, embedder: Embedder, route: Route, settings: Settings
) -> list[Excerpt]:
    def search(filters: SearchFilters, top_k: int) -> list[Any]:
        params = SearchParams(
            top_k=top_k,
            candidates=settings.retrieval_candidates,
            min_similarity=settings.retrieval_min_similarity,
            rrf_k=settings.rrf_k,
        )
        hits, _ = hybrid_search(conn, embedder, route.search_query, filters, params)
        return hits

    job_filter = SearchFilters(kind="job", job_numbers=route.job_numbers or None)
    job_hits = search(job_filter, settings.chat_job_k)
    resume_hits = search(SearchFilters(kind="resume"), settings.chat_resume_k)
    return number_excerpts(job_hits, resume_hits, budget_chars=settings.chat_context_chars)


def _fit_results(conn: chat_repo.Conn, route: Route, jobs: dict[int, str]) -> list[FitResult]:
    in_scope = route.job_numbers or sorted(jobs)
    summaries = {s["job_number"]: s for s in analysis_repo.list_summaries(conn)}
    results = []
    for number in in_scope:
        summary = summaries.get(number)
        if summary is None or summary["status"] != "ready":
            results.append(FitResult(job_number=number, title=jobs[number], score=None))
            continue
        matches = [
            (m["priority"], m["requirement_text"], m["verdict"])
            for m in analysis_repo.get_matches(conn, summary["id"])
        ]
        results.append(
            FitResult(
                job_number=number, title=jobs[number], score=summary["score"], matches=matches
            )
        )
    return results


def _source(excerpt: Excerpt) -> dict[str, Any]:
    hit = excerpt.hit
    return {
        "chunk_id": str(hit.chunk_id),
        "document_id": str(hit.document_id),
        "document_title": hit.document_title,
        "kind": hit.kind,
        "job_number": hit.job_number,
        "section": hit.section,
    }


def _call(
    step: str, result: LLMResult | None, prompt_version: str | None = None
) -> dict[str, Any]:
    data = asdict(result) if result else {}
    data.pop("text", None)  # never store raw model output twice
    return {"step": step, **data, **({"prompt_version": prompt_version} if prompt_version else {})}


def _store(
    conn: chat_repo.Conn,
    conversation_id: UUID,
    question: str,
    reply: str,
    citations: list[dict[str, Any]],
    grounded: bool | None,
    trace: dict[str, Any],
    timings: dict[str, int],
    started: float,
) -> tuple[dict[str, Any], dict[str, Any]]:
    timings["total"] = round((time.perf_counter() - started) * 1000)
    trace["timings_ms"] = timings
    user = chat_repo.add_message(conn, conversation_id, role="user", content=question)
    assistant = chat_repo.add_message(
        conn, conversation_id, role="assistant", content=reply, citations=citations,
        grounded=grounded, trace=trace,
    )
    chat_repo.touch(conn, conversation_id, title_if_empty=question[:60])
    route = trace.get("route") or {}
    calls = trace.get("llm_calls") or []
    logger.info(
        "chat turn",
        extra={"conversation_id": str(conversation_id), "intent": route.get("intent"),
               "router_fallback": route.get("fallback"),
               "retrieved": len(trace.get("retrieved") or []),
               "citations": len(citations), "rejected_citations": trace.get("rejected_citations"),
               "grounded": grounded, "guardrails": trace.get("guardrails") or [],
               "llm_calls": len(calls),
               "tokens": sum(c.get("tokens_in", 0) + c.get("tokens_out", 0) for c in calls),
               "timings_ms": timings},
    )
    return user, assistant
