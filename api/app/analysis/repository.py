"""SQL for analyses and their per-requirement matches."""

from dataclasses import asdict
from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from app.analysis.schemas import Match
from app.analysis.scoring import Fit

Conn = psycopg.Connection[dict[str, Any]]

_SUMMARY = """SELECT a.id, a.job_id, d.job_number, d.title AS job_title, a.status, a.error,
                     a.score, a.must_have_gaps, a.breakdown, a.model, a.prompt_version,
                     a.created_at
              FROM analyses a JOIN documents d ON d.id = a.job_id"""


def start(conn: Conn, job_id: UUID, resume_id: UUID, model: str, prompt_version: str) -> UUID:
    """Replace any previous analysis of this job with a new 'processing' one."""
    conn.execute("DELETE FROM analyses WHERE job_id=%s", (job_id,))
    row = conn.execute(
        """INSERT INTO analyses (job_id, resume_id, model, prompt_version)
           VALUES (%s, %s, %s, %s) RETURNING id""",
        (job_id, resume_id, model, prompt_version),
    ).fetchone()
    assert row is not None
    return row["id"]  # type: ignore[no-any-return]


def finish(conn: Conn, analysis_id: UUID, fit: Fit, matches: list[Match]) -> None:
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO matches (analysis_id, position, requirement_text, priority, category,
                   skill, verdict, quote, quote_verified, reason, demoted, evidence)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            [
                (analysis_id, pos, m.requirement.text, m.requirement.priority,
                 m.requirement.category, m.requirement.skill, m.verdict, m.quote,
                 m.quote_verified, m.reason, m.demoted,
                 Jsonb([{**asdict(e), "chunk_id": str(e.chunk_id)} for e in m.evidence]))
                for pos, m in enumerate(matches)
            ],
        )
    conn.execute(
        """UPDATE analyses SET status='ready', score=%s, must_have_gaps=%s, breakdown=%s
           WHERE id=%s""",
        (fit.score, fit.must_have_gaps, Jsonb(fit.breakdown), analysis_id),
    )


def fail(conn: Conn, analysis_id: UUID, error: str) -> None:
    conn.execute(
        "UPDATE analyses SET status='failed', error=%s WHERE id=%s", (error[:300], analysis_id)
    )


def get_for_job(conn: Conn, job_id: UUID) -> dict[str, Any] | None:
    return conn.execute(f"{_SUMMARY} WHERE a.job_id=%s", (job_id,)).fetchone()


def list_summaries(conn: Conn) -> list[dict[str, Any]]:
    return conn.execute(f"{_SUMMARY} ORDER BY d.job_number").fetchall()


def get_matches(conn: Conn, analysis_id: UUID) -> list[dict[str, Any]]:
    return conn.execute(
        """SELECT requirement_text, priority, category, skill, verdict, quote, quote_verified,
                  reason, demoted, evidence
           FROM matches WHERE analysis_id=%s ORDER BY position""",
        (analysis_id,),
    ).fetchall()


def delete_for_document(conn: Conn, doc_id: UUID) -> None:
    """A re-processed job or resume makes its analyses stale."""
    conn.execute("DELETE FROM analyses WHERE job_id=%s OR resume_id=%s", (doc_id, doc_id))
