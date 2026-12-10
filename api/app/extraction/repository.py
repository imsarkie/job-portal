"""SQL for extraction results: `profiles` (resumes) and `requirements` (jobs)."""

from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

Conn = psycopg.Connection[dict[str, Any]]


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


def requirements_source(conn: Conn, doc_id: UUID) -> str | None:
    """Which model (or the form) produced a job's requirements."""
    row = conn.execute(
        "SELECT model FROM requirements WHERE document_id=%s LIMIT 1", (doc_id,)
    ).fetchone()
    return row["model"] if row else None


def get_requirements(conn: Conn, doc_id: UUID) -> list[dict[str, Any]]:
    return conn.execute(
        """SELECT id, text, priority, category, skill, min_years, quote, quote_verified
           FROM requirements WHERE document_id=%s ORDER BY position""",
        (doc_id,),
    ).fetchall()
