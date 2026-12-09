"""Fit analysis use-case: check preconditions, then (in the background) for every requirement
retrieve evidence -> judge -> verify -> score -> store.
"""

import logging
import time
from uuid import UUID

from app.analysis import repository as analysis_repo
from app.analysis.evidence import find_evidence
from app.analysis.judge import JUDGE_PROMPT_VERSION, judge_requirements
from app.analysis.schemas import RequirementInput
from app.analysis.scoring import compute_fit
from app.core.config import Settings
from app.core.db import connect
from app.core.errors import ConfigError, PreconditionFailed
from app.documents import repository as docs_repo
from app.extraction import repository as extraction_repo
from app.indexing.embeddings import Embedder
from app.llm.client import LLM, LLMError
from app.llm.structured import StructuredOutputError
from app.retrieval.service import SearchParams

logger = logging.getLogger("analysis")


def judge_model(settings: Settings) -> str:
    return settings.validate_model_slug(settings.judge_model or settings.extract_model)


def start_analysis(
    conn: analysis_repo.Conn, job_id: UUID, llm: LLM | None, settings: Settings
) -> UUID:
    """Validate everything the run needs, so failures are immediate and readable (409/503)."""
    job = docs_repo.get(conn, job_id)
    if job is None or job["kind"] != "job":
        raise PreconditionFailed("Job not found.", 404)
    if llm is None:
        raise PreconditionFailed(
            "Fit analysis needs an LLM: set OPENROUTER_API_KEY and JUDGE_MODEL.", 503
        )
    resume = docs_repo.get_resume(conn)
    if resume is None:
        raise PreconditionFailed("Upload a resume first.")
    for doc, name in ((resume, "resume"), (job, "job posting")):
        if doc["status"] == "processing":
            raise PreconditionFailed(f"The {name} is still being processed. Try again shortly.")
        if doc["status"] == "failed":
            raise PreconditionFailed(f"Processing the {name} failed. Re-process it first.")
    if not extraction_repo.get_requirements(conn, job_id):
        raise PreconditionFailed("No requirements were extracted from this job. Re-process it.")
    return analysis_repo.start(
        conn, job_id, resume["id"], judge_model(settings), JUDGE_PROMPT_VERSION
    )


def run_analysis(
    analysis_id: UUID, job_id: UUID, *, llm: LLM, embedder: Embedder, settings: Settings
) -> None:
    """Background task: ends as status 'ready' (with score) or 'failed' (with a reason)."""
    params = SearchParams(
        top_k=settings.analysis_evidence_k,
        candidates=settings.retrieval_candidates,
        min_similarity=settings.retrieval_min_similarity,
        rrf_k=settings.rrf_k,
    )
    started = time.perf_counter()
    with connect() as conn:
        try:
            requirements = [
                RequirementInput(
                    id=r["id"], text=r["text"], priority=r["priority"],
                    category=r["category"], skill=r["skill"],
                )
                for r in extraction_repo.get_requirements(conn, job_id)
            ]
            items = [(r, find_evidence(conn, embedder, r, params)) for r in requirements]
            matches = judge_requirements(
                llm,
                model=judge_model(settings),
                items=items,
                repair_attempts=settings.structured_repair_attempts,
            )
            fit = compute_fit([(m.requirement.priority, m.verdict) for m in matches])
            analysis_repo.finish(conn, analysis_id, fit, matches)
            logger.info(
                "analysis finished",
                extra={"analysis_id": str(analysis_id), "job_id": str(job_id),
                       "requirements": len(matches), "score": fit.score,
                       "must_have_gaps": fit.must_have_gaps,
                       "no_evidence": sum(not ev for _, ev in items),
                       "demoted": sum(m.demoted for m in matches),
                       "duration_ms": round((time.perf_counter() - started) * 1000)},
            )
        except (LLMError, StructuredOutputError, ConfigError) as exc:
            conn.rollback()
            analysis_repo.fail(conn, analysis_id, f"Analysis failed: {exc}")
            logger.warning(
                "analysis failed",
                extra={"analysis_id": str(analysis_id), "error_type": type(exc).__name__},
            )
        except Exception:  # top-level task boundary: record, never crash the worker
            logger.exception("analysis crashed", extra={"analysis_id": str(analysis_id)})
            conn.rollback()
            analysis_repo.fail(conn, analysis_id, "Analysis failed unexpectedly. See server logs.")
