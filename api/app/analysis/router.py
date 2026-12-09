"""HTTP endpoints for fit analysis."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

from app.analysis import repository as analysis_repo
from app.analysis.schemas import AnalysisOut, AnalysisSummary
from app.analysis.service import run_analysis, start_analysis
from app.core.config import Settings, get_settings
from app.core.db import get_conn
from app.core.errors import PreconditionFailed
from app.indexing.embeddings import Embedder, get_embedder
from app.llm.client import LLM
from app.llm.factory import get_llm

router = APIRouter(tags=["analysis"])

Conn = Annotated[Any, Depends(get_conn)]


@router.post("/jobs/{job_id}/analysis", response_model=AnalysisSummary, status_code=202)
def run(
    job_id: UUID,
    conn: Conn,
    background: BackgroundTasks,
    llm: Annotated[LLM | None, Depends(get_llm)],
    embedder: Annotated[Embedder, Depends(get_embedder)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    """Start (or restart) the fit analysis of one job against the current resume."""
    try:
        analysis_id = start_analysis(conn, job_id, llm, settings)
    except PreconditionFailed as exc:
        raise HTTPException(exc.status_code, exc.reason) from exc
    conn.commit()
    assert llm is not None  # start_analysis guarantees it
    background.add_task(
        run_analysis, analysis_id, job_id, llm=llm, embedder=embedder, settings=settings
    )
    return _get(conn, job_id)


@router.get("/jobs/{job_id}/analysis", response_model=AnalysisOut)
def get(job_id: UUID, conn: Conn) -> dict[str, Any]:
    summary = _get(conn, job_id)
    return {**summary, "matches": analysis_repo.get_matches(conn, summary["id"])}


@router.get("/analyses", response_model=list[AnalysisSummary])
def list_all(conn: Conn) -> list[dict[str, Any]]:
    """One summary per analysed job (score, gaps, status) for the overview."""
    return analysis_repo.list_summaries(conn)


def _get(conn: Any, job_id: UUID) -> dict[str, Any]:
    row = analysis_repo.get_for_job(conn, job_id)
    if row is None:
        raise HTTPException(404, "This job has not been analysed yet.")
    return row
