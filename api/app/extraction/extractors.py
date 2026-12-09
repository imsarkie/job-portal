"""LLM extraction of a resume profile and job requirements, with code-side verification."""

import re
from pathlib import Path

from app.extraction.schemas import JobRequirements, ResumeProfile, VerifiedRequirement
from app.llm.client import LLM
from app.llm.structured import generate_structured

PROMPTS = Path(__file__).parent.parent / "llm" / "prompts"
RESUME_PROMPT_VERSION = "resume_profile.v1"
JOB_PROMPT_VERSION = "job_requirements.v1"


def _prompt(name: str) -> str:
    return (PROMPTS / f"{name}.md").read_text()


def wrap_document(text: str) -> str:
    """Delimit untrusted text. Strip our own tag so a document cannot close it early."""
    safe = re.sub(r"</?document>", "", text, flags=re.IGNORECASE)
    return f"<document>\n{safe}\n</document>"


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def quote_in_text(quote: str, text: str) -> bool:
    """Whitespace/case-insensitive substring check. Catches paraphrased or invented quotes."""
    q = _norm(quote)
    return bool(q) and q in _norm(text)


def extract_resume_profile(
    llm: LLM, *, model: str, text: str, repair_attempts: int = 2
) -> ResumeProfile:
    profile, _ = generate_structured(
        llm,
        model=model,
        system=_prompt(RESUME_PROMPT_VERSION),
        user=wrap_document(text),
        schema=ResumeProfile,
        repair_attempts=repair_attempts,
    )
    haystack = _norm(text)
    # Guard against invented skills: keep only those that literally appear in the resume.
    profile.skills = [s for s in profile.skills if _norm(s) in haystack]
    return profile


def extract_job_requirements(
    llm: LLM, *, model: str, text: str, repair_attempts: int = 2
) -> tuple[JobRequirements, list[VerifiedRequirement]]:
    job, _ = generate_structured(
        llm,
        model=model,
        system=_prompt(JOB_PROMPT_VERSION),
        user=wrap_document(text),
        schema=JobRequirements,
        repair_attempts=repair_attempts,
    )
    verified = [
        VerifiedRequirement(**r.model_dump(), quote_verified=quote_in_text(r.quote, text))
        for r in job.requirements
    ]
    return job, verified
