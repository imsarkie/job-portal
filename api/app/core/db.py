"""Database access: connections and a tiny forward-only migration runner."""

from collections.abc import Iterator
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from app.core.config import get_settings

# api/migrations, next to the app package (/srv/migrations in the container)
MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"


def connect(database_url: str | None = None) -> psycopg.Connection[dict[str, object]]:
    url = database_url or get_settings().database_url
    return psycopg.connect(url, row_factory=dict_row)


def get_conn() -> Iterator[psycopg.Connection[dict[str, object]]]:
    """FastAPI dependency: one connection per request, committed on success."""
    with connect() as conn:
        yield conn


def migrate(database_url: str | None = None) -> list[str]:
    """Apply any unapplied *.sql files in order. Returns the names applied."""
    applied: list[str] = []
    with connect(database_url) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name text PRIMARY KEY)")
        done = {r["name"] for r in conn.execute("SELECT name FROM schema_migrations")}
        for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
            if path.name in done:
                continue
            conn.execute(path.read_text())
            conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (path.name,))
            applied.append(path.name)
    return applied
