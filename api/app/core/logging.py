"""Structured logs: one JSON object per line on stdout, stamped with the request id.

Rules (also in CLAUDE.md): log ids, counts, models, timings and outcomes. Never log document
text, chat messages, prompts or model output: resumes are personal data.
"""

import json
import logging
import re
import sys
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

request_id: ContextVar[str | None] = ContextVar("request_id", default=None)

_VALID_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_STANDARD = set(vars(logging.LogRecord("", 0, "", 0, "", None, None))) | {
    "message", "asctime", "request_id", "taskName",
}


def new_request_id(incoming: str | None) -> str:
    """Reuse a caller's id (for tracing across services) only if it is safe to log."""
    return incoming if incoming and _VALID_ID.match(incoming) else uuid.uuid4().hex[:16]


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "logger": record.name,
            "msg": record.getMessage(),
        }
        rid = getattr(record, "request_id", None)
        if rid:
            data["request_id"] = rid
        data.update(
            {k: v for k, v in vars(record).items() if k not in _STANDARD and not k.startswith("_")}
        )
        if record.exc_info:
            data["error"] = self.formatException(record.exc_info)
        return json.dumps(data, default=str)


def configure_logging(level: str = "INFO") -> None:
    """Idempotent: safe to call from the app factory and from tests."""
    base_factory = logging.getLogRecordFactory()
    if not getattr(base_factory, "stamps_request_id", False):

        def factory(*args: Any, **kwargs: Any) -> logging.LogRecord:
            record = base_factory(*args, **kwargs)
            record.request_id = request_id.get()
            return record

        factory.stamps_request_id = True  # type: ignore[attr-defined]
        logging.setLogRecordFactory(factory)

    root = logging.getLogger()
    root.handlers = [h for h in root.handlers if not getattr(h, "job_portal", False)]
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    handler.job_portal = True  # type: ignore[attr-defined]
    root.addHandler(handler)
    root.setLevel(level)
    logging.getLogger("uvicorn.access").disabled = True  # replaced by our "request" line
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
