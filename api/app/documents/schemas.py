from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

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


_Line = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]


class JobForm(BaseModel):
    """A job typed into the form."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=120)
    company: str = Field("", max_length=120)
    description: str = Field("", max_length=20_000)
    must_have: list[_Line] = Field(default_factory=list, max_length=30)
    nice_to_have: list[_Line] = Field(default_factory=list, max_length=30)

    @model_validator(mode="after")
    def _needs_a_requirement(self) -> Self:
        self.must_have = [item for item in self.must_have if item]
        self.nice_to_have = [item for item in self.nice_to_have if item]
        if not self.must_have and not self.nice_to_have:
            raise ValueError("Add at least one requirement.")
        return self


class JobDraft(BaseModel):
    """Form fields read from a posting, for the user to check before saving."""

    title: str
    company: str
    description: str
    must_have: list[str]
    nice_to_have: list[str]
    removed: list[str] = []  # sentences the guardrails took out of the posting
