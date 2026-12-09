from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.extraction.schemas import ResumeProfile, VerifiedRequirement

DocumentKind = Literal["resume", "job"]

MAX_JOBS = 5


class Section(BaseModel):
    """A labelled span of the cleaned text. `start`/`end` index into Document.text."""

    name: str
    heading: str | None
    text: str
    start: int
    end: int


class GuardrailFlag(BaseModel):
    kind: Literal["instruction", "hidden_characters"]
    text: str


class DocumentSummary(BaseModel):
    id: UUID
    kind: DocumentKind
    title: str
    job_number: int | None
    status: str  # processing (indexing/extracting) | ready | failed (see error)
    error: str | None
    char_count: int
    created_at: datetime
    guardrail_flags: list[GuardrailFlag] = []  # what upload guardrails removed


class RequirementOut(VerifiedRequirement):
    id: UUID


class DocumentDetail(DocumentSummary):
    text: str
    sections: list[Section]
    profile: ResumeProfile | None = None  # resumes
    requirements: list[RequirementOut] = []  # jobs
