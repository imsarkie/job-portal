"""Run extraction for one stored document and persist the outcome (never raises)."""

import logging
from uuid import UUID

import psycopg

from app.core.config import Settings
from app.core.db import connect
from app.core.errors import ConfigError
from app.documents import repository as repo
from app.extraction import repository as extraction_repo
from app.extraction.extractors import (
    JOB_PROMPT_VERSION,
    RESUME_PROMPT_VERSION,
    extract_job_requirements,
    extract_resume_profile,
)
from app.llm.client import LLM, LLMError
from app.llm.structured import StructuredOutputError

logger = logging.getLogger("extract")


def run_extraction(doc_id: UUID, llm: LLM, settings: Settings) -> None:
    """Background task: sets status to 'ready' or 'failed' (with a user-readable reason)."""
    try:
        with connect() as conn:
            row = repo.get(conn, doc_id)
            if row is None:
                return
            try:
                model = settings.validate_model_slug(settings.extract_model)
                attempts = settings.structured_repair_attempts
                if row["kind"] == "resume":
                    profile = extract_resume_profile(
                        llm, model=model, text=row["text"], repair_attempts=attempts
                    )
                    extraction_repo.save_profile(
                        conn, doc_id, profile.model_dump(), model, RESUME_PROMPT_VERSION
                    )
                else:
                    _, reqs = extract_job_requirements(
                        llm, model=model, text=row["text"], repair_attempts=attempts
                    )
                    extraction_repo.replace_requirements(
                        conn, doc_id, [r.model_dump() for r in reqs], model, JOB_PROMPT_VERSION
                    )
                repo.set_status(conn, doc_id, "ready")
            except (LLMError, StructuredOutputError, ConfigError) as exc:
                logger.warning("extraction failed", extra={"doc_id": str(doc_id)})
                repo.set_status(conn, doc_id, "failed", str(exc)[:300])
    except psycopg.Error:
        logger.exception("extraction could not be saved", extra={"doc_id": str(doc_id)})
