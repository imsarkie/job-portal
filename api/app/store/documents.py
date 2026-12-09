"""Persistence for documents. SQL only; no parsing or HTTP concerns."""

from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from app.domain.documents import MAX_JOBS, DocumentKind

Conn = psycopg.Connection[dict[str, Any]]

_SUMMARY_COLS = (
    "id, kind, title, job_number, status, error, length(text) AS char_count, created_at"
)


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
    status: str = "ready",
) -> UUID:
    row = conn.execute(
        """INSERT INTO documents (kind, title, job_number, text, content_hash, status)
           VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
        (kind, title, job_number, text, content_hash, status),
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


def save_profile(
    conn: Conn, doc_id: UUID, data: dict[str, Any], model: str, prompt_version: str
) -> None:
    conn.execute("DELETE FROM profiles WHERE document_id=%s", (doc_id,))
    conn.execute(
        "INSERT INTO profiles (document_id, data, model, prompt_version) VALUES (%s,%s,%s,%s)",
        (doc_id, Jsonb(data), model, prompt_version),
    )


def get_profile(conn: Conn, doc_id: UUID) -> dict[str, Any] | None:
    row = conn.execute("SELECT data FROM profiles WHERE document_id=%s", (doc_id,)).fetchone()
    return row["data"] if row else None


def replace_requirements(
    conn: Conn, doc_id: UUID, items: list[dict[str, Any]], model: str, prompt_version: str
) -> None:
    conn.execute("DELETE FROM requirements WHERE document_id=%s", (doc_id,))
    for pos, r in enumerate(items):
        conn.execute(
            """INSERT INTO requirements (document_id, position, text, priority, category, skill,
                   min_years, quote, quote_verified, model, prompt_version)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (doc_id, pos, r["text"], r["priority"], r["category"], r["skill"], r["min_years"],
             r["quote"], r["quote_verified"], model, prompt_version),
        )


def get_requirements(conn: Conn, doc_id: UUID) -> list[dict[str, Any]]:
    return conn.execute(
        """SELECT id, text, priority, category, skill, min_years, quote, quote_verified
           FROM requirements WHERE document_id=%s ORDER BY position""",
        (doc_id,),
    ).fetchall()
