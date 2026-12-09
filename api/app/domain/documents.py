from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

DocumentKind = Literal["resume", "job"]

MAX_JOBS = 5


class Section(BaseModel):
    """A labelled span of the cleaned text. `start`/`end` index into Document.text."""

    name: str
    heading: str | None
    text: str
    start: int
    end: int


class DocumentSummary(BaseModel):
    id: UUID
    kind: DocumentKind
    title: str
    job_number: int | None
    status: str
    char_count: int
    created_at: datetime


class DocumentDetail(DocumentSummary):
    text: str
    sections: list[Section]
