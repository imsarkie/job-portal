"""Background work after an upload: index the document, then (if an LLM is set) extract.

Runs outside the request, so it never raises: every outcome ends as status 'ready' or
'failed' with a reason the UI can show.

Order matters: indexing is local and deterministic, so it runs first and succeeds even when
the LLM is missing or rate-limited.
"""

import logging
import time
from uuid import UUID

from app.analysis import repository as analysis_repo
from app.core.config import Settings
from app.core.db import connect
from app.core.errors import ConfigError
from app.documents import repository as repo
from app.documents.job_form import FORM_SOURCE
from app.extraction import repository as extraction_repo
from app.extraction.extractors import (
    JOB_PROMPT_VERSION,
    RESUME_PROMPT_VERSION,
    extract_job_requirements,
    extract_resume_profile,
)
from app.guardrails.pii import redact_contact_details
from app.indexing.embeddings import Embedder
from app.indexing.service import index_document
from app.llm.client import LLM, LLMError
from app.llm.structured import StructuredOutputError

logger = logging.getLogger("processing")


def process_document(
    doc_id: UUID, *, embedder: Embedder, llm: LLM | None, settings: Settings
) -> None:
    started = time.perf_counter()
    with connect() as conn:
        doc = repo.get(conn, doc_id)
        if doc is None:
            return  # deleted before we got to it
        analysis_repo.delete_for_document(conn, doc_id)  # its chunks/requirements change

        try:
            chunks = index_document(conn, doc, embedder)
            conn.commit()  # chunks are useful even if extraction fails below
        except Exception as exc:  # top-level task boundary: record, never crash the worker
            logger.exception("indexing failed", extra={"doc_id": str(doc_id)})
            conn.rollback()
            repo.set_status(conn, doc_id, "failed", f"Indexing failed: {exc}"[:300])
            return

        # Requirements typed into the job form are the user's own; never replace them.
        typed = extraction_repo.requirements_source(conn, doc_id) == FORM_SOURCE
        extract = llm is not None and not typed
        if llm is not None and extract:
            try:
                _extract(conn, doc, llm, settings)
            except (LLMError, StructuredOutputError, ConfigError) as exc:
                logger.warning("extraction failed", extra={"doc_id": str(doc_id)})
                repo.set_status(conn, doc_id, "failed", f"Extraction failed: {exc}"[:300])
                return

        repo.set_status(conn, doc_id, "ready")
        logger.info(
            "document processed",
            extra={"doc_id": str(doc_id), "kind": doc["kind"], "chunks": chunks,
                   "extracted": extract, "status": "ready",
                   "guardrail_flags": len(doc.get("guardrail_flags") or []),
                   "duration_ms": round((time.perf_counter() - started) * 1000)},
        )


def _extract(conn: repo.Conn, doc: dict[str, object], llm: LLM, settings: Settings) -> None:
    doc_id = UUID(str(doc["id"]))
    # Contact details never leave the machine: the LLM provider only sees redacted text.
    text = redact_contact_details(str(doc["text"]))
    model = settings.validate_model_slug(settings.extract_model)
    attempts = settings.structured_repair_attempts
    if doc["kind"] == "resume":
        profile = extract_resume_profile(llm, model=model, text=text, repair_attempts=attempts)
        extraction_repo.save_profile(
            conn, doc_id, profile.model_dump(), model, RESUME_PROMPT_VERSION
        )
    else:
        _, reqs = extract_job_requirements(llm, model=model, text=text, repair_attempts=attempts)
        extraction_repo.replace_requirements(
            conn, doc_id, [r.model_dump() for r in reqs], model, JOB_PROMPT_VERSION
        )
