"""The judge: an LLM rates each requirement strong / partial / missing against retrieved
resume evidence. Code then checks every claim before it is believed.

Checks (each one is cheap and catches a real failure mode of small free models):
- No evidence retrieved -> "missing" without calling the LLM (nothing to judge, saves a call).
- The model's quote must appear in that requirement's evidence; if not, the verdict is
  demoted to "missing" and the UI says why. A verdict without real evidence is not shown.
- A requirement the model skipped is "missing", flagged the same way.

Requirements are sent in batches: one call per requirement would hit free-tier rate limits,
one call for everything would overload small models' attention.
"""

from collections.abc import Iterator
from pathlib import Path

from app.analysis.schemas import Assessment, Evidence, JudgeOutput, Match, RequirementInput
from app.extraction.extractors import wrap_document
from app.guardrails.grounding import quote_in_text
from app.llm.client import LLM
from app.llm.structured import generate_structured

JUDGE_PROMPT_VERSION = "judge_fit.v2"
BATCH_SIZE = 6
_PROMPT = (Path(__file__).parent.parent / "llm" / "prompts" / f"{JUDGE_PROMPT_VERSION}.md")

_SECTION_LABELS = {"header": "Profile", "nice_to_have": "Nice to have"}

Item = tuple[RequirementInput, list[Evidence]]


def judge_requirements(
    llm: LLM, *, model: str, items: list[Item], repair_attempts: int = 2
) -> list[Match]:
    """Returns one Match per item, in the same order as `items`."""
    results: dict[int, Match] = {}
    to_ask: list[tuple[int, Item]] = []
    for index, (req, evidence) in enumerate(items):
        if evidence:
            to_ask.append((index, (req, evidence)))
        else:
            results[index] = Match(
                requirement=req,
                verdict="missing",
                quote="",
                quote_verified=False,
                reason="No related text was found in the resume.",
                demoted=False,
            )

    system = _PROMPT.read_text()
    for batch in _batches(to_ask, BATCH_SIZE):
        output, _ = generate_structured(
            llm,
            model=model,
            system=system,
            user=render_batch([item for _, item in batch]),
            schema=JudgeOutput,
            repair_attempts=repair_attempts,
        )
        by_number: dict[int, Assessment] = {}
        for assessment in output.assessments:
            by_number.setdefault(assessment.requirement, assessment)  # first answer wins
        for number, (index, (req, evidence)) in enumerate(batch, start=1):
            results[index] = verify(req, evidence, by_number.get(number))

    return [results[i] for i in range(len(items))]


def render_batch(items: list[Item]) -> str:
    """Numbered requirements, each followed by its own lettered excerpts, as untrusted data."""
    blocks: list[str] = []
    for number, (req, evidence) in enumerate(items, start=1):
        lines = [f"REQUIREMENT {number} ({req.priority}-have): {req.text}"]
        for letter, ev in zip("abcdefghij", evidence, strict=False):
            label = _SECTION_LABELS.get(ev.section, ev.section.capitalize())
            lines.append(f"  Excerpt {number}{letter} (Resume › {label}):")
            lines.extend(f"    {line}" for line in ev.text.splitlines())
        blocks.append("\n".join(lines))
    return wrap_document("\n\n".join(blocks))


def verify(req: RequirementInput, evidence: list[Evidence], assessment: Assessment | None) -> Match:
    if assessment is None:
        return Match(
            requirement=req,
            verdict="missing",
            quote="",
            quote_verified=False,
            reason="The model returned no assessment for this requirement.",
            demoted=True,
            evidence=evidence,
        )
    if assessment.verdict == "missing":
        return Match(
            requirement=req,
            verdict="missing",
            quote="",
            quote_verified=False,
            reason=assessment.reason,
            demoted=False,
            evidence=evidence,
        )
    source = "\n".join(ev.text for ev in evidence)
    if not quote_in_text(assessment.quote, source):
        return Match(
            requirement=req,
            verdict="missing",
            quote=assessment.quote,
            quote_verified=False,
            reason=(
                f"The model rated this '{assessment.verdict}', but its quote is not in the "
                "resume, so it is not counted."
            ),
            demoted=True,
            evidence=evidence,
        )
    return Match(
        requirement=req,
        verdict=assessment.verdict,
        quote=assessment.quote,
        quote_verified=True,
        reason=assessment.reason,
        demoted=False,
        evidence=evidence,
    )


def _batches[T](items: list[T], size: int) -> Iterator[list[T]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]
