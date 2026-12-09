"""Build what the answer model sees, within a fixed budget.

Context management choices:
- Excerpts are numbered [E1].. so answers can cite them, interleaved job/resume so neither side
  crowds the other out, deduplicated, and cut at a character budget (skip, don't truncate: a
  half chunk can lose the words a quote needs).
- Fit results come from the database (computed in code) so scores are never the model's guess.
- History is a short window of recent messages, each truncated: enough to resolve "the second
  one", not enough to drown the excerpts.
"""

import re
from dataclasses import dataclass, field
from itertools import zip_longest

from app.extraction.extractors import wrap_document
from app.retrieval.schemas import SearchHit

_SECTION_LABELS = {"header": "Profile", "nice_to_have": "Nice to have"}
_JOB_MENTION = re.compile(r"\bjob\s*#?\s*([1-5])\b", re.IGNORECASE)
_FAKE_MARKER = re.compile(r"\[\s*(E\d+)\s*\]", re.IGNORECASE)


@dataclass(frozen=True)
class Excerpt:
    ref: str
    hit: SearchHit


@dataclass(frozen=True)
class FitResult:
    job_number: int
    title: str
    score: int | None  # None = not analysed (or not finished)
    matches: list[tuple[str, str, str]] = field(default_factory=list)  # priority, text, verdict


def number_excerpts(
    job_hits: list[SearchHit], resume_hits: list[SearchHit], *, budget_chars: int
) -> list[Excerpt]:
    excerpts: list[Excerpt] = []
    seen: set[object] = set()
    used = 0
    for pair in zip_longest(job_hits, resume_hits):
        for hit in pair:
            if hit is None or hit.chunk_id in seen or used + len(hit.text) > budget_chars:
                continue
            seen.add(hit.chunk_id)
            used += len(hit.text)
            excerpts.append(Excerpt(ref=f"E{len(excerpts) + 1}", hit=hit))
    return excerpts


def excerpt_text(hit: SearchHit) -> str:
    """Chunk text as the model sees it. "[E1]" written inside a document becomes "(E1)", so
    a document cannot plant citation markers that look like ours."""
    return _FAKE_MARKER.sub(lambda m: f"({m.group(1).upper()})", hit.text)


def source_label(hit: SearchHit) -> str:
    section = _SECTION_LABELS.get(hit.section, hit.section.replace("_", " ").capitalize())
    if hit.kind == "resume":
        return f"Resume › {section}"
    return f"Job #{hit.job_number} ({hit.document_title}) › {section}"


def render_context(excerpts: list[Excerpt], fit: list[FitResult]) -> str:
    parts = ["EXCERPTS:"]
    parts += [f"[{e.ref}] {source_label(e.hit)}\n{excerpt_text(e.hit)}" for e in excerpts]
    if not excerpts:
        parts.append("(none)")
    if fit:
        lines = ["FIT RESULTS (computed by the app):"]
        for result in fit:
            label = f"Job #{result.job_number} ({result.title})"
            if result.score is None:
                lines.append(f"{label}: not analysed yet")
                continue
            lines.append(f"{label}: fit score {result.score}/100")
            lines += [f"  - [{p}] {text}: {verdict}" for p, text, verdict in result.matches]
        parts.append("\n".join(lines))
    return wrap_document("\n\n".join(parts))


def history_text(messages: list[tuple[str, str]], *, max_messages: int, max_chars: int) -> str:
    recent = messages[-max_messages:] if max_messages else []
    if not recent:
        return "(none)"
    return "\n".join(
        f"{role.capitalize()}: {text[:max_chars]}{'…' if len(text) > max_chars else ''}"
        for role, text in recent
    )


def mentioned_job_numbers(text: str) -> set[int]:
    """'job 2', 'Job #3': explicit mentions are resolved in code, not left to the router."""
    return {int(n) for n in _JOB_MENTION.findall(text)}
