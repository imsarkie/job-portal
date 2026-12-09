"""Typed shapes the LLM must produce. Field descriptions double as instructions in the schema."""

from typing import Literal

from pydantic import BaseModel, Field

Priority = Literal["must", "nice"]
Category = Literal[
    "technical_skill", "experience_years", "domain", "soft_skill", "education", "other"
]


class Role(BaseModel):
    title: str
    company: str | None = None
    start: str | None = Field(None, description="As written, e.g. 'Jan 2021' or '2021'")
    end: str | None = Field(None, description="As written, or 'Present'")
    skills_used: list[str] = Field(
        default_factory=list, description="Skills evidenced in this role"
    )


class ResumeProfile(BaseModel):
    """Structured view of a resume. Contact details are deliberately NOT extracted (PII)."""

    headline: str | None = Field(
        None, description="Current/most recent title or one-line summary"
    )
    total_years_experience: float | None = Field(
        None, description="Only if stated or clearly computable from dates; otherwise null"
    )
    roles: list[Role] = Field(default_factory=list)
    skills: list[str] = Field(
        default_factory=list,
        description="Canonical skill names (e.g. 'Kubernetes', not 'K8s') present in the text",
    )
    education: list[str] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)


class Requirement(BaseModel):
    text: str = Field(description="The requirement, concise, in your own words")
    priority: Priority = Field(
        description="'must' if required/mandatory; 'nice' if preferred/bonus/nice-to-have"
    )
    category: Category
    skill: str | None = Field(None, description="Canonical skill name if this names one, else null")
    min_years: float | None = Field(None, description="Minimum years if stated, else null")
    quote: str = Field(description="Exact verbatim snippet from the job text supporting this")


class JobRequirements(BaseModel):
    title: str | None = None
    company: str | None = None
    seniority: str | None = Field(None, description="e.g. junior, mid, senior, lead, if stated")
    requirements: list[Requirement] = Field(default_factory=list)


class VerifiedRequirement(Requirement):
    """A requirement after code checked that its quote really appears in the job text."""

    quote_verified: bool
