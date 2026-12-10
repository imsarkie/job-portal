"""Pure helpers for jobs typed into the form: text to index, and requirements without an LLM.

Requirements are read back from the *sanitised* text, so a form field passes through the same
guardrails as an uploaded posting.
"""

from app.extraction.schemas import Priority, VerifiedRequirement
from app.guardrails.injection import REMOVED
from app.ingestion.sections import sectionize

FORM_SOURCE = "manual"  # stored as the "model" of typed requirements
FORM_VERSION = "job_form.v1"

_SECTIONS: dict[str, Priority] = {"requirements": "must", "nice_to_have": "nice"}


def compose_job_text(
    *, title: str, company: str, description: str, must_have: list[str], nice_to_have: list[str]
) -> str:
    # The trailing full stop keeps a title like "Requirements Engineer" from reading as a heading.
    position = f"{_one_line(title)} at {_one_line(company)}" if company else _one_line(title)
    parts = [f"Position: {position}."]
    if description.strip():
        parts.append(f"About\n{description.strip()}")
    for heading, items in (("Requirements", must_have), ("Nice to have", nice_to_have)):
        if items:
            parts.append("\n".join([heading, *(f"- {_one_line(item)}" for item in items)]))
    return "\n\n".join(parts)


def requirements_from_text(text: str) -> list[VerifiedRequirement]:
    found: list[VerifiedRequirement] = []
    for section in sectionize(text, "job"):
        priority = _SECTIONS.get(section.name)
        if priority is None:
            continue
        for line in section.text.split("\n"):
            item = line.removeprefix("- ").replace(REMOVED, "").strip()
            if line.startswith("- ") and item:
                found.append(
                    VerifiedRequirement(
                        text=item, priority=priority, category="other", skill=None,
                        min_years=None, quote=item, quote_verified=True,
                    )
                )
    return found


def description_of(text: str) -> str:
    """The parts of a posting that are not its requirement lists."""
    return "\n\n".join(
        f"{s.heading}\n{s.text}" if s.heading else s.text
        for s in sectionize(text, "job")
        if s.name not in _SECTIONS
    )


def _one_line(value: str) -> str:
    return " ".join(value.split())
