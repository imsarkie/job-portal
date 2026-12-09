import json
import logging

import pytest

from app.core.logging import JsonFormatter, configure_logging, new_request_id, request_id


@pytest.fixture(autouse=True)
def _factory() -> None:
    configure_logging()  # installs the record factory that stamps request ids


def _format(msg: str, **extra: object) -> dict[str, object]:
    record = logging.getLogger("test").makeRecord("test", logging.INFO, "f.py", 1, msg, (), None, extra=extra)
    return json.loads(JsonFormatter().format(record))  # type: ignore[no-any-return]


def test_one_json_object_per_line_with_extras() -> None:
    data = _format("llm call", model="vendor/m:free", latency_ms=812)
    assert data["msg"] == "llm call" and data["level"] == "info" and data["logger"] == "test"
    assert data["model"] == "vendor/m:free" and data["latency_ms"] == 812
    assert "ts" in data and "request_id" not in data  # outside a request


def test_request_id_is_stamped_from_context() -> None:
    token = request_id.set("abc123")
    try:
        assert _format("inside")["request_id"] == "abc123"
    finally:
        request_id.reset(token)


def test_exceptions_are_serialised() -> None:
    try:
        raise ValueError("boom")
    except ValueError:
        record = logging.getLogger("t").makeRecord("t", logging.ERROR, "f", 1, "failed", (), __import__("sys").exc_info())
    data = json.loads(JsonFormatter().format(record))
    assert "ValueError: boom" in data["error"]


def test_non_json_values_do_not_break_logging() -> None:
    from uuid import UUID
    assert _format("x", doc_id=UUID(int=1))["doc_id"] == "00000000-0000-0000-0000-000000000001"


@pytest.mark.parametrize("incoming", ["req-42", "a1b2c3", "trace.id_9"])
def test_valid_incoming_request_ids_are_kept(incoming: str) -> None:
    assert new_request_id(incoming) == incoming


@pytest.mark.parametrize("incoming", [None, "", "x" * 65, "has space", "<script>", "a\"b"])
def test_missing_or_unsafe_ids_are_replaced(incoming: str | None) -> None:
    rid = new_request_id(incoming)
    assert rid != incoming and len(rid) == 16
