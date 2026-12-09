"""Persistence for documents. SQL only; no parsing or HTTP concerns."""

from typing import Any
from uuid import UUID

import psycopg

from app.domain.documents import MAX_JOBS, DocumentKind

Conn = psycopg.Connection[dict[str, Any]]

_SUMMARY_COLS = "id, kind, title, job_number, status, length(text) AS char_count, created_at"


def free_job_number(conn: Conn) -> int | None:
    rows = conn.execute("SELECT job_number FROM documents WHERE kind='job'")
    used = {r["job_number"] for r in rows}
    return next((n for n in range(1, MAX_JOBS + 1) if n not in used), None)


def hash_exists(conn: Conn, kind: DocumentKind, content_hash: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM documents WHERE kind=%s AND content_hash=%s", (kind, content_hash)
    ).fetchone()
    return row is not None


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
) -> UUID:
    row = conn.execute(
        """INSERT INTO documents (kind, title, job_number, text, content_hash)
           VALUES (%s, %s, %s, %s, %s) RETURNING id""",
        (kind, title, job_number, text, content_hash),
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
