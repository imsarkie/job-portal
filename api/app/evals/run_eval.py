"""Evaluate retrieval, the fit judge and chat citations on a small hand-labelled set.

    docker compose run --rm -v ./docs:/srv/docs api python -m app.evals.run_eval \
        --out /srv/docs/eval-results.md

Uses its own database (jobportal_eval), rebuilt on every run, and the real embedding model
and LLMs from the environment. Three numbers:

1. Evidence found: for requirements the resume does show, did retrieval bring back the line?
2. Judge agreement: does the judge's verdict match the label (strong / partial / missing)?
3. Citations verified: of the quotes chat answers cited, how many were really in the source?
   Plus: answerable questions got at least one verified citation; unanswerable ones did not
   invent the missing fact (each has a `must_not_contain` pattern, e.g. any money figure).

Free models vary between runs, so treat one run as a sample, not a benchmark.
"""

import argparse
import json
import time
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, urlunparse
from uuid import uuid4

import psycopg

from app.analysis.evidence import find_evidence
from app.analysis.judge import JUDGE_PROMPT_VERSION, judge_requirements
from app.analysis.schemas import RequirementInput
from app.analysis.service import judge_model
from app.chat import repository as chat_repo
from app.chat.service import NOT_FOUND, AnswerFailed, answer_model, ask, router_model
from app.core.config import Settings, get_settings
from app.core.db import connect, migrate
from app.documents import repository as docs_repo
from app.documents.service import UploadInput, create_document
from app.evals.metrics import agreement, cell, evidence_found, invented, rate
from app.indexing.embeddings import Embedder, FastEmbedder
from app.indexing.service import index_document
from app.llm.client import LLM, LLMError
from app.llm.factory import build_llm
from app.llm.structured import StructuredOutputError
from app.retrieval.service import SearchParams

GOLDEN = Path(__file__).parent / "golden.json"
EVAL_DB = "jobportal_eval"


def _eval_database(base_url: str) -> str:
    url = urlunparse(urlparse(base_url)._replace(path=f"/{EVAL_DB}"))
    with psycopg.connect(base_url, autocommit=True) as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname=%s", (EVAL_DB,)).fetchone():
            conn.execute(f"CREATE DATABASE {EVAL_DB}")
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
    migrate(url)
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("TRUNCATE documents, conversations CASCADE")
    return url


def _load(conn: Any, kind: str, text: str, embedder: Embedder) -> None:
    doc_id = create_document(
        conn, UploadInput(kind=kind, title=None, text=text),  # type: ignore[arg-type]
        max_upload_mb=5, initial_status="ready",
    )
    index_document(conn, docs_repo.get(conn, doc_id), embedder)  # type: ignore[arg-type]
    conn.commit()


def _judge_section(
    conn: Any, golden: dict[str, Any], llm: LLM, embedder: Embedder, settings: Settings
) -> list[str]:
    params = SearchParams(
        top_k=settings.analysis_evidence_k,
        candidates=settings.retrieval_candidates,
        min_similarity=settings.retrieval_min_similarity,
        rrf_k=settings.rrf_k,
    )
    cases = golden["requirements"]
    inputs = [
        RequirementInput(id=uuid4(), text=c["text"], priority=c["priority"],
                         category=c["category"], skill=c["skill"])
        for c in cases
    ]
    items = [(r, find_evidence(conn, embedder, r, params)) for r in inputs]
    matches = judge_requirements(
        llm, model=judge_model(settings), items=items,
        repair_attempts=settings.structured_repair_attempts,
    )

    lines = ["| Requirement | Label | Judge | Evidence found | Note |", "|---|---|---|---|---|"]
    found = [evidence_found(c["evidence"], [e.text for e in ev])
             for c, (_, ev) in zip(cases, items, strict=True)]
    for case, match, hit in zip(cases, matches, found, strict=True):
        ok = "✓" if case["expected"] == match.verdict else "✗"
        note = "demoted: quote not in evidence" if match.demoted else cell(match.reason, 70)
        evidence = {None: "–", True: "yes", False: "**no**"}[hit]
        lines.append(f"| {case['text']} | {case['expected']} | {match.verdict} {ok} | "
                     f"{evidence} | {note} |")

    scored = [h for h in found if h is not None]
    pairs: list[tuple[str, str]] = [
        (c["expected"], m.verdict) for c, m in zip(cases, matches, strict=True)
    ]
    agreed, total = agreement(pairs)
    return [
        f"- **Evidence found:** {rate(sum(scored), len(scored))} "
        "(requirements the resume shows)",
        f"- **Judge agreement:** {rate(agreed, total)}",
        "",
        *lines,
    ]


def _chat_section(
    conn: Any, golden: dict[str, Any], llm: LLM, embedder: Embedder, settings: Settings
) -> list[str]:
    conversation = chat_repo.create_conversation(conn)["id"]
    verified = rejected = answered_ok = unanswerable_ok = 0
    lines = ["| Question | Expected | Result | Citations (verified / rejected) |",
             "|---|---|---|---|"]
    for q in golden["questions"]:
        try:
            _, reply = ask(conn, conversation, q["text"], llm=llm, embedder=embedder,
                           settings=settings)
        except (AnswerFailed, LLMError, StructuredOutputError) as exc:
            lines.append(f"| {q['text']} | {'answer' if q['answerable'] else 'decline'} | "
                         f"error: {str(exc)[:60]} | – |")
            continue
        n_ok = len(reply["citations"])
        n_bad = (reply["trace"] or {}).get("rejected_citations", 0)
        verified, rejected = verified + n_ok, rejected + n_bad
        if q["answerable"]:
            good = n_ok > 0
            answered_ok += good
        else:
            good = not invented(reply["content"], q["must_not_contain"])
            unanswerable_ok += good
        result = "not found" if reply["content"] == NOT_FOUND else cell(reply["content"], 60)
        lines.append(f"| {q['text']} | {'answer' if q['answerable'] else 'decline'} | "
                     f"{'✓' if good else '✗'} {result} | {n_ok} / {n_bad} |")
    conn.commit()

    answerable = sum(q["answerable"] for q in golden["questions"])
    return [
        f"- **Citations verified:** {rate(verified, verified + rejected)}",
        f"- **Answerable questions with a verified source:** {rate(answered_ok, answerable)}",
        f"- **Unanswerable questions without an invented answer:** "
        f"{rate(unanswerable_ok, len(golden['questions']) - answerable)}",
        "",
        *lines,
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, help="also write the report to this markdown file")
    args = parser.parse_args()

    settings = get_settings()
    llm = build_llm(settings)
    if llm is None:
        print("No LLM configured: set OPENROUTER_API_KEY and the model variables.")
        return 2
    golden = json.loads(GOLDEN.read_text())
    embedder = FastEmbedder(settings.embed_model, settings.embed_cache_dir)
    started = time.perf_counter()

    with connect(_eval_database(settings.database_url)) as conn:
        _load(conn, "resume", golden["resume"], embedder)
        _load(conn, "job", golden["job"], embedder)
        judge = _judge_section(conn, golden, llm, embedder, settings)
        chat = _chat_section(conn, golden, llm, embedder, settings)

    report = [
        f"# Evaluation run, {date.today().isoformat()}",
        "",
        f"Judge `{judge_model(settings)}` ({JUDGE_PROMPT_VERSION}) · "
        f"router `{router_model(settings)}` · answer `{answer_model(settings)}` · "
        f"embeddings `{settings.embed_model}` · {round(time.perf_counter() - started)} s",
        "",
        "## Fit judge (10 labelled requirements)",
        *judge,
        "",
        "## Chat",
        *chat,
        "",
    ]
    text = "\n".join(report)
    print(text)
    if args.out:
        args.out.write_text(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
