"""SQL for conversations and messages."""

from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

Conn = psycopg.Connection[dict[str, Any]]

_CONVERSATION = "SELECT id, title, created_at, updated_at FROM conversations"
_MESSAGE = """SELECT id, role, content, citations, grounded, trace, created_at
              FROM messages"""


def create_conversation(conn: Conn) -> dict[str, Any]:
    row = conn.execute(
        "INSERT INTO conversations DEFAULT VALUES RETURNING id, title, created_at, updated_at"
    ).fetchone()
    assert row is not None
    return row


def list_conversations(conn: Conn) -> list[dict[str, Any]]:
    return conn.execute(f"{_CONVERSATION} ORDER BY updated_at DESC").fetchall()


def get_conversation(conn: Conn, conversation_id: UUID) -> dict[str, Any] | None:
    return conn.execute(f"{_CONVERSATION} WHERE id=%s", (conversation_id,)).fetchone()


def delete_conversation(conn: Conn, conversation_id: UUID) -> bool:
    cur = conn.execute("DELETE FROM conversations WHERE id=%s", (conversation_id,))
    return cur.rowcount > 0


def list_messages(conn: Conn, conversation_id: UUID) -> list[dict[str, Any]]:
    return conn.execute(
        f"{_MESSAGE} WHERE conversation_id=%s ORDER BY seq", (conversation_id,)
    ).fetchall()


def recent_turns(conn: Conn, conversation_id: UUID, limit: int) -> list[tuple[str, str]]:
    """The last `limit` messages, oldest first, as (role, content)."""
    rows = conn.execute(
        "SELECT role, content FROM messages WHERE conversation_id=%s ORDER BY seq DESC LIMIT %s",
        (conversation_id, limit),
    ).fetchall()
    return [(r["role"], r["content"]) for r in reversed(rows)]


def add_message(
    conn: Conn,
    conversation_id: UUID,
    *,
    role: str,
    content: str,
    citations: list[dict[str, Any]] | None = None,
    grounded: bool | None = None,
    trace: dict[str, Any] | None = None,
) -> dict[str, Any]:
    row = conn.execute(
        """INSERT INTO messages (conversation_id, role, content, citations, grounded, trace)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id, role, content, citations, grounded, trace, created_at""",
        (conversation_id, role, content, Jsonb(citations or []), grounded,
         Jsonb(trace) if trace is not None else None),
    ).fetchone()
    assert row is not None
    return row


def touch(conn: Conn, conversation_id: UUID, title_if_empty: str) -> None:
    conn.execute(
        """UPDATE conversations
           SET updated_at = now(), title = CASE WHEN title = '' THEN %s ELSE title END
           WHERE id=%s""",
        (title_if_empty, conversation_id),
    )
