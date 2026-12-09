"""Tests run against a separate `jobportal_test` database so dev data is never touched."""

import os
from collections.abc import Iterator
from urllib.parse import urlparse, urlunparse

import psycopg
import pytest
from fastapi.testclient import TestClient

TEST_DB = "jobportal_test"


def _prepare_test_database() -> str:
    base = os.environ.get("DATABASE_URL", "postgresql://jobportal:jobportal@db:5432/jobportal")
    parsed = urlparse(base)
    test_url = urlunparse(parsed._replace(path=f"/{TEST_DB}"))
    with psycopg.connect(base, autocommit=True) as conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname=%s", (TEST_DB,)).fetchone()
        if not exists:
            conn.execute(f"CREATE DATABASE {TEST_DB}")
    with psycopg.connect(test_url, autocommit=True) as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
    return test_url


os.environ["DATABASE_URL"] = _prepare_test_database()

from app.config import get_settings  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture
def client() -> Iterator[TestClient]:
    get_settings.cache_clear()
    with TestClient(app) as c:  # context manager runs the lifespan (migrations)
        with psycopg.connect(get_settings().database_url, autocommit=True) as conn:
            conn.execute("TRUNCATE documents")
        yield c
