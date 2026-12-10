"""Upload use-case: raw bytes or pasted text -> validated, cleaned, sanitised, stored document.

Kept free of FastAPI so it can be tested and reused (e.g. a CLI importer) without HTTP.
"""

import hashlib
from dataclasses import dataclass
from uuid import UUID

from app.core.errors import DocumentRejected
from app.documents import repository as repo
from app.documents.job_form import (
    FORM_SOURCE,
    FORM_VERSION,
    compose_job_text,
    description_of,
    requirements_from_text,
)
from app.documents.schemas import MAX_JOBS, DocumentKind, JobDraft, JobForm
from app.extraction import repository as extraction_repo
from app.extraction.extractors import extract_job_requirements
from app.guardrails.injection import REMOVED, Finding, sanitize_document
from app.guardrails.pii import redact_contact_details
from app.ingestion import limits
from app.ingestion.clean import clean_text
from app.ingestion.parse import parse_upload
from app.llm.client import LLM


@dataclass(frozen=True)
class UploadInput:
    kind: DocumentKind
    title: str | None
    filename: str | None = None
    data: bytes | None = None
    text: str | None = None


def create_document(
    conn: repo.Conn, upload: UploadInput, *, max_upload_mb: int, initial_status: str
) -> UUID:
    """Validate, parse, clean and store. Raises DocumentRejected with a user-facing reason."""
    text, findings = _read(upload, max_upload_mb=max_upload_mb)

    content_hash = hashlib.sha256(text.encode()).hexdigest()
    if repo.hash_exists(conn, upload.kind, content_hash):
        raise DocumentRejected("This document has already been uploaded.", 409)

    job_number: int | None = None
    if upload.kind == "job":
        job_number = repo.free_job_number(conn)
        if job_number is None:
            raise DocumentRejected(f"Job limit reached ({MAX_JOBS}). Delete one first.", 409)
    else:
        repo.delete_resume(conn)  # one resume per workspace; a new upload replaces it

    return repo.insert(
        conn,
        kind=upload.kind,
        title=(upload.title or _default_title(upload.kind, text, upload.filename))[:200],
        job_number=job_number,
        text=text,
        content_hash=content_hash,
        status=initial_status,
        guardrail_flags=[{"kind": f.kind, "text": f.text} for f in findings],
    )


def create_form_job(conn: repo.Conn, form: JobForm, *, max_upload_mb: int) -> UUID:
    """Store a typed job and its requirements. No LLM is involved."""
    composed = compose_job_text(**form.model_dump())
    if len(composed) < limits.MIN_TEXT_CHARS:
        raise DocumentRejected("Add a short description or a few more requirements.")
    title = f"{form.title} at {form.company}" if form.company else form.title
    doc_id = create_document(
        conn,
        UploadInput(kind="job", title=title, text=composed),
        max_upload_mb=max_upload_mb,
        initial_status="processing",
    )
    doc = repo.get(conn, doc_id)
    assert doc is not None  # inserted just above, same transaction
    requirements = requirements_from_text(doc["text"])
    if not requirements:
        raise DocumentRejected("No usable requirement is left after the safety checks.")
    extraction_repo.replace_requirements(
        conn, doc_id, [r.model_dump() for r in requirements], FORM_SOURCE, FORM_VERSION
    )
    return doc_id


def draft_job(
    upload: UploadInput, *, llm: LLM, model: str, max_upload_mb: int, repair_attempts: int
) -> JobDraft:
    """Read a posting into form fields. Nothing is stored."""
    text, findings = _read(upload, max_upload_mb=max_upload_mb)
    job, requirements = extract_job_requirements(
        llm, model=model, text=redact_contact_details(text), repair_attempts=repair_attempts
    )
    return JobDraft(
        title=(job.title or "")[:120],
        company=(job.company or "")[:120],
        description=description_of(text.replace(REMOVED, ""))[:20_000].strip(),
        must_have=[r.text[:300] for r in requirements if r.priority == "must"][:30],
        nice_to_have=[r.text[:300] for r in requirements if r.priority == "nice"][:30],
        removed=[f.text for f in findings if f.kind == "instruction"],
    )


def _read(upload: UploadInput, *, max_upload_mb: int) -> tuple[str, list[Finding]]:
    """File or pasted text -> clean, sanitised, size-checked text."""
    if (upload.data is None) == (upload.text is None):
        raise DocumentRejected("Provide exactly one of 'file' or 'text'.")
    if upload.data is not None:
        limits.check_size(len(upload.data), max_upload_mb)
        pages = parse_upload(upload.filename or "", upload.data, max_pages=limits.MAX_PDF_PAGES)
    else:
        pages = [upload.text or ""]
    text, findings = sanitize_document(clean_text(pages), upload.kind)
    limits.check_text(text)
    return text, findings


def _default_title(kind: DocumentKind, text: str, filename: str | None) -> str:
    if filename:
        return filename
    first_line = next((ln for ln in text.split("\n") if ln.strip()), "")
    return first_line[:80] or ("Resume" if kind == "resume" else "Job posting")
