"""Shapes for the fit/gap engine: what the judge LLM returns, and what the API returns."""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.analysis.scoring import Priority, Verdict

# --- LLM output (validated by the repair loop) --------------------------------------------


class Assessment(BaseModel):
    requirement: int = Field(description="The requirement number, e.g. 1")
    verdict: Verdict
    quote: str = Field(description="Exact words copied from one excerpt; empty if missing")
    reason: str = Field(description="One specific sentence")


class JudgeOutput(BaseModel):
    assessments: list[Assessment]


# --- internal ------------------------------------------------------------------------------


@dataclass(frozen=True)
class RequirementInput:
    id: UUID
    text: str
    priority: Priority
    category: str
    skill: str | None


@dataclass(frozen=True)
class Evidence:
    chunk_id: UUID
    section: str
    text: str
    similarity: float | None


@dataclass(frozen=True)
class Match:
    requirement: RequirementInput
    verdict: Verdict
    quote: str
    quote_verified: bool
    reason: str
    demoted: bool  # our checks overrode the model's verdict (see reason)
    evidence: list[Evidence] = field(default_factory=list)


# --- API -----------------------------------------------------------------------------------


class EvidenceOut(BaseModel):
    chunk_id: UUID
    section: str
    text: str
    similarity: float | None


class MatchOut(BaseModel):
    requirement_text: str
    priority: Priority
    category: str
    skill: str | None
    verdict: Verdict
    quote: str
    quote_verified: bool
    reason: str
    demoted: bool
    evidence: list[EvidenceOut]


class AnalysisSummary(BaseModel):
    id: UUID
    job_id: UUID
    job_number: int
    job_title: str
    status: str  # processing | ready | failed
    error: str | None
    score: int | None
    must_have_gaps: int | None
    breakdown: dict[str, dict[str, int]] | None
    model: str
    prompt_version: str
    created_at: datetime


class AnalysisOut(AnalysisSummary):
    matches: list[MatchOut]
