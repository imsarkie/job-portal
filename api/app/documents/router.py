"""HTTP endpoints for documents. Thin: translate HTTP <-> service calls, nothing else."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile

from app.core.config import Settings, get_settings
from app.core.db import get_conn
from app.core.errors import DocumentRejected
from app.documents import repository as repo
from app.documents.processing import run_extraction
from app.documents.schemas import DocumentDetail, DocumentKind, DocumentSummary
from app.documents.service import UploadInput, create_document
from app.extraction import repository as extraction_repo
from app.ingestion.sections import sectionize
from app.llm.client import LLM
from app.llm.factory import get_llm

router = APIRouter(prefix="/documents", tags=["documents"])

Conn = Annotated[Any, Depends(get_conn)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
LLMDep = Annotated[LLM | None, Depends(get_llm)]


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
    data = await file.read(settings.max_upload_mb * 1024 * 1024 + 1) if file else None
    upload = UploadInput(
        kind=kind, title=title, filename=file.filename if file else None, data=data, text=text
    )
    try:
        doc_id = create_document(
            conn,
            upload,
            max_upload_mb=settings.max_upload_mb,
            initial_status="processing" if llm else "ready",
        )
    except DocumentRejected as exc:
        raise HTTPException(exc.status_code, exc.reason) from exc
    conn.commit()  # background processing uses its own connection and must see the row
    if llm:
        background.add_task(run_extraction, doc_id, llm, settings)
    return _summary(conn, doc_id)


@router.get("", response_model=list[DocumentSummary])
def list_documents(conn: Conn) -> list[dict[str, Any]]:
    return repo.list_all(conn)


@router.get("/{doc_id}", response_model=DocumentDetail)
def get_document(doc_id: UUID, conn: Conn) -> dict[str, Any]:
    row = _summary(conn, doc_id)
    is_resume = row["kind"] == "resume"
    return {
        **row,
        "sections": sectionize(row["text"], row["kind"]),
        "profile": extraction_repo.get_profile(conn, doc_id) if is_resume else None,
        "requirements": [] if is_resume else extraction_repo.get_requirements(conn, doc_id),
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
    _summary(conn, doc_id)
    repo.set_status(conn, doc_id, "processing")
    conn.commit()
    background.add_task(run_extraction, doc_id, llm, settings)
    return _summary(conn, doc_id)


def _summary(conn: Any, doc_id: UUID) -> dict[str, Any]:
    row = repo.get(conn, doc_id)
    if row is None:
        raise HTTPException(404, "Document not found.")
    return row
