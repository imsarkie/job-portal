"""Upload use-case: raw bytes or pasted text -> validated, cleaned, sanitised, stored document.

Kept free of FastAPI so it can be tested and reused (e.g. a CLI importer) without HTTP.
"""

import hashlib
from dataclasses import dataclass
from uuid import UUID

from app.core.errors import DocumentRejected
from app.documents import repository as repo
from app.documents.schemas import MAX_JOBS, DocumentKind
from app.guardrails.injection import sanitize_document
from app.ingestion import limits
from app.ingestion.clean import clean_text
from app.ingestion.parse import parse_upload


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
    if (upload.data is None) == (upload.text is None):
        raise DocumentRejected("Provide exactly one of 'file' or 'text'.")

    if upload.data is not None:
        limits.check_size(len(upload.data), max_upload_mb)
        pages = parse_upload(upload.filename or "", upload.data, max_pages=limits.MAX_PDF_PAGES)
    else:
        pages = [upload.text or ""]
    text, findings = sanitize_document(clean_text(pages), upload.kind)
    limits.check_text(text)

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


def _default_title(kind: DocumentKind, text: str, filename: str | None) -> str:
    if filename:
        return filename
    first_line = next((ln for ln in text.split("\n") if ln.strip()), "")
    return first_line[:80] or ("Resume" if kind == "resume" else "Job posting")
