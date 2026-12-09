"""SQL for the `documents` table. No parsing, no HTTP."""

from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from app.documents.schemas import MAX_JOBS, DocumentKind

Conn = psycopg.Connection[dict[str, Any]]

_SUMMARY_COLS = (
    "id, kind, title, job_number, status, error, length(text) AS char_count, created_at,"
    " guardrail_flags"
)


def free_job_number(conn: Conn) -> int | None:
    """Lowest unused slot in 1..MAX_JOBS, so 'Job #2' keeps meaning the same posting."""
    rows = conn.execute("SELECT job_number FROM documents WHERE kind='job'")
    used = {r["job_number"] for r in rows}
    return next((n for n in range(1, MAX_JOBS + 1) if n not in used), None)


def hash_exists(conn: Conn, kind: DocumentKind, content_hash: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM documents WHERE kind=%s AND content_hash=%s", (kind, content_hash)
    ).fetchone()
    return row is not None


def get_resume(conn: Conn) -> dict[str, Any] | None:
    return conn.execute(
        f"SELECT {_SUMMARY_COLS} FROM documents WHERE kind='resume'"
    ).fetchone()


def delete_resume(conn: Conn) -> None:
    conn.execute("DELETE FROM documents WHERE kind='resume'")


def insert(
    conn: Conn,
    *,
    kind: DocumentKind,
    title: str,
    job_number: int | None,
    text: str,
    content_hash: str,
    status: str,
    guardrail_flags: list[dict[str, str]] | None = None,
) -> UUID:
    row = conn.execute(
        """INSERT INTO documents
               (kind, title, job_number, text, content_hash, status, guardrail_flags)
           VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (kind, title, job_number, text, content_hash, status, Jsonb(guardrail_flags or [])),
    ).fetchone()
    assert row is not None
    return row["id"]  # type: ignore[no-any-return]


def list_all(conn: Conn) -> list[dict[str, Any]]:
    return conn.execute(
        f"SELECT {_SUMMARY_COLS} FROM documents ORDER BY kind DESC, job_number, created_at"
    ).fetchall()


def get(conn: Conn, doc_id: UUID) -> dict[str, Any] | None:
    return conn.execute(
        f"SELECT {_SUMMARY_COLS}, text FROM documents WHERE id=%s", (doc_id,)
    ).fetchone()


def delete(conn: Conn, doc_id: UUID) -> bool:
    return conn.execute("DELETE FROM documents WHERE id=%s", (doc_id,)).rowcount > 0


def set_status(conn: Conn, doc_id: UUID, status: str, error: str | None = None) -> None:
    conn.execute("UPDATE documents SET status=%s, error=%s WHERE id=%s", (status, error, doc_id))
