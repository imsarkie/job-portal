import hashlib
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile

from app.api.deps import get_llm
from app.config import Settings, get_settings
from app.domain.documents import DocumentDetail, DocumentKind, DocumentSummary
from app.extract.pipeline import run_extraction
from app.ingest import limits
from app.ingest.clean import clean_text
from app.ingest.errors import DocumentRejected
from app.ingest.parse import parse_upload
from app.ingest.sectionize import sectionize
from app.llm.client import LLM
from app.store import documents as repo
from app.store.db import get_conn

router = APIRouter(prefix="/documents", tags=["documents"])

Conn = Annotated[Any, Depends(get_conn)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
LLMDep = Annotated[LLM | None, Depends(get_llm)]


def _default_title(kind: DocumentKind, text: str, filename: str | None) -> str:
    if filename:
        return filename
    first_line = next((ln for ln in text.split("\n") if ln.strip()), "")
    return first_line[:80] or ("Resume" if kind == "resume" else "Job posting")


@router.post("", response_model=DocumentSummary, status_code=201)
async def upload_document(
    conn: Conn,
    settings: SettingsDep,
    llm: LLMDep,
    background: BackgroundTasks,
    kind: Annotated[DocumentKind, Form()],
    title: Annotated[str | None, Form()] = None,
    text: Annotated[str | None, Form()] = None,
    file: Annotated[UploadFile | None, File()] = None,
) -> dict[str, Any]:
    if (file is None) == (text is None):
        raise HTTPException(422, "Provide exactly one of 'file' or 'text'.")
    try:
        if file is not None:
            max_bytes = settings.max_upload_mb * 1024 * 1024
            data = await file.read(max_bytes + 1)
            limits.check_size(len(data), settings.max_upload_mb)
            pages = parse_upload(file.filename or "", data, max_pages=limits.MAX_PDF_PAGES)
        else:
            pages = [text or ""]
        cleaned = clean_text(pages)
        limits.check_text(cleaned)

        content_hash = hashlib.sha256(cleaned.encode()).hexdigest()
        if repo.hash_exists(conn, kind, content_hash):
            raise DocumentRejected("This document has already been uploaded.", 409)

        job_number: int | None = None
        if kind == "job":
            job_number = repo.free_job_number(conn)
            if job_number is None:
                raise DocumentRejected("Job limit reached (5). Delete one first.", 409)
        else:
            repo.delete_resume(conn)  # a workspace has one resume; uploading replaces it

        doc_id = repo.insert(
            conn,
            kind=kind,
            title=(title or _default_title(kind, cleaned, file.filename if file else None))[:200],
            job_number=job_number,
            text=cleaned,
            content_hash=content_hash,
            status="processing" if llm else "ready",
        )
    except DocumentRejected as exc:
        raise HTTPException(exc.status_code, exc.reason) from exc
    row = repo.get(conn, doc_id)
    assert row is not None
    conn.commit()  # extraction runs on its own connection and must see the row
    if llm:
        background.add_task(run_extraction, doc_id, llm, settings)
    return row


@router.get("", response_model=list[DocumentSummary])
def list_documents(conn: Conn) -> list[dict[str, Any]]:
    return repo.list_all(conn)


@router.get("/{doc_id}", response_model=DocumentDetail)
def get_document(doc_id: UUID, conn: Conn) -> dict[str, Any]:
    row = repo.get(conn, doc_id)
    if row is None:
        raise HTTPException(404, "Document not found.")
    return {
        **row,
        "sections": sectionize(row["text"], row["kind"]),
        "profile": repo.get_profile(conn, doc_id) if row["kind"] == "resume" else None,
        "requirements": repo.get_requirements(conn, doc_id) if row["kind"] == "job" else [],
    }


@router.delete("/{doc_id}", status_code=204)
def delete_document(doc_id: UUID, conn: Conn) -> None:
    if not repo.delete(conn, doc_id):
        raise HTTPException(404, "Document not found.")


@router.post("/{doc_id}/extract", response_model=DocumentSummary, status_code=202)
def re_extract(
    doc_id: UUID, conn: Conn, settings: SettingsDep, llm: LLMDep, background: BackgroundTasks
) -> dict[str, Any]:
    """Retry or refresh LLM extraction (e.g. after a failure or a model change)."""
    if llm is None:
        raise HTTPException(
            503, "LLM is not configured (set OPENROUTER_API_KEY and EXTRACT_MODEL)."
        )
    if repo.get(conn, doc_id) is None:
        raise HTTPException(404, "Document not found.")
    repo.set_status(conn, doc_id, "processing")
    conn.commit()
    background.add_task(run_extraction, doc_id, llm, settings)
    row = repo.get(conn, doc_id)
    assert row is not None
    return row
