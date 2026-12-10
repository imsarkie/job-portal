"""HTTP endpoints for documents. Thin: translate HTTP <-> service calls, nothing else."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool

from app.core.config import Settings, get_settings
from app.core.db import get_conn
from app.core.errors import DocumentRejected
from app.documents import repository as repo
from app.documents.processing import process_document
from app.documents.schemas import (
    DocumentDetail,
    DocumentKind,
    DocumentSummary,
    JobDraft,
    JobForm,
)
from app.documents.service import UploadInput, create_document, create_form_job, draft_job
from app.extraction import repository as extraction_repo
from app.indexing import repository as chunk_repo
from app.indexing.embeddings import Embedder, get_embedder
from app.indexing.schemas import ChunkOut
from app.ingestion.sections import sectionize
from app.llm.client import LLM, LLMError
from app.llm.factory import get_llm
from app.llm.structured import StructuredOutputError

router = APIRouter(prefix="/documents", tags=["documents"])
jobs_router = APIRouter(prefix="/jobs", tags=["jobs"])

Conn = Annotated[Any, Depends(get_conn)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
LLMDep = Annotated[LLM | None, Depends(get_llm)]
EmbedderDep = Annotated[Embedder, Depends(get_embedder)]


@router.post("", response_model=DocumentSummary, status_code=201)
async def upload_document(
    conn: Conn,
    settings: SettingsDep,
    llm: LLMDep,
    embedder: EmbedderDep,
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
            initial_status="processing",
        )
    except DocumentRejected as exc:
        raise HTTPException(exc.status_code, exc.reason) from exc
    conn.commit()  # background processing uses its own connection and must see the row
    background.add_task(
        process_document, doc_id, embedder=embedder, llm=llm, settings=settings
    )
    return _summary(conn, doc_id)


@jobs_router.post("", response_model=DocumentSummary, status_code=201)
def create_job(
    form: JobForm,
    conn: Conn,
    settings: SettingsDep,
    llm: LLMDep,
    embedder: EmbedderDep,
    background: BackgroundTasks,
) -> dict[str, Any]:
    try:
        doc_id = create_form_job(conn, form, max_upload_mb=settings.max_upload_mb)
    except DocumentRejected as exc:
        raise HTTPException(exc.status_code, exc.reason) from exc
    conn.commit()
    background.add_task(
        process_document, doc_id, embedder=embedder, llm=llm, settings=settings
    )
    return _summary(conn, doc_id)


@jobs_router.post("/draft", response_model=JobDraft)
async def draft_from_posting(
    settings: SettingsDep,
    llm: LLMDep,
    text: Annotated[str | None, Form()] = None,
    file: Annotated[UploadFile | None, File()] = None,
) -> JobDraft:
    """Read a pasted or uploaded posting into form fields. Saves nothing."""
    if llm is None:
        raise HTTPException(503, "Reading a posting needs an LLM; fill in the form instead.")
    data = await file.read(settings.max_upload_mb * 1024 * 1024 + 1) if file else None
    upload = UploadInput(
        kind="job", title=None, filename=file.filename if file else None, data=data, text=text
    )
    try:
        # A slow, blocking model call: keep it off the event loop.
        return await run_in_threadpool(
            draft_job,
            upload,
            llm=llm,
            model=settings.validate_model_slug(settings.extract_model),
            max_upload_mb=settings.max_upload_mb,
            repair_attempts=settings.structured_repair_attempts,
        )
    except DocumentRejected as exc:
        raise HTTPException(exc.status_code, exc.reason) from exc
    except (LLMError, StructuredOutputError) as exc:
        raise HTTPException(502, "Could not read the posting. Retry or fill in the form.") from exc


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


@router.get("/{doc_id}/chunks", response_model=list[ChunkOut])
def list_chunks(doc_id: UUID, conn: Conn) -> list[dict[str, Any]]:
    """How the document was chunked for retrieval, with each chunk's context prefix."""
    _summary(conn, doc_id)
    return chunk_repo.list_chunks(conn, doc_id)


@router.post("/{doc_id}/process", response_model=DocumentSummary, status_code=202)
def reprocess(
    doc_id: UUID,
    conn: Conn,
    settings: SettingsDep,
    llm: LLMDep,
    embedder: EmbedderDep,
    background: BackgroundTasks,
) -> dict[str, Any]:
    """Re-run indexing and extraction (after a failure, a model change or a chunking change)."""
    _summary(conn, doc_id)
    repo.set_status(conn, doc_id, "processing")
    conn.commit()
    background.add_task(
        process_document, doc_id, embedder=embedder, llm=llm, settings=settings
    )
    return _summary(conn, doc_id)


def _summary(conn: Any, doc_id: UUID) -> dict[str, Any]:
    row = repo.get(conn, doc_id)
    if row is None:
        raise HTTPException(404, "Document not found.")
    return row
