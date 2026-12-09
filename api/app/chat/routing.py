"""Step 1 of a chat turn: classify the message and rewrite it as a standalone search query.

One small-model call does both (saves a free-tier request). The router is an optimisation,
not a gate: if it fails (free models are often rate-limited), the turn continues as a plain
document question.
"""

from dataclasses import dataclass
from pathlib import Path

from app.chat.context import mentioned_job_numbers
from app.chat.schemas import Intent, RouteOutput
from app.extraction.extractors import wrap_document
from app.llm.client import LLM, LLMError, LLMResult
from app.llm.structured import StructuredOutputError, generate_structured

ROUTE_PROMPT_VERSION = "route_query.v1"
_PROMPTS = Path(__file__).parent.parent / "llm" / "prompts"
PROMPT_PATH = _PROMPTS / f"{ROUTE_PROMPT_VERSION}.md"
MAX_QUERY_CHARS = 300


@dataclass(frozen=True)
class Route:
    intent: Intent
    job_numbers: list[int]  # validated against existing slots; empty = all jobs
    search_query: str
    fallback: bool  # True when the router failed and defaults were used
    llm: LLMResult | None = None


def route_message(
    llm: LLM,
    *,
    model: str,
    message: str,
    history: str,
    jobs: dict[int, str],
    previous_question: str | None = None,
    repair_attempts: int = 1,
) -> Route:
    job_list = "\n".join(f"Job #{n}: {title}" for n, title in sorted(jobs.items())) or "(none)"
    user = wrap_document(f"JOBS:\n{job_list}\n\nCONVERSATION:\n{history}\n\nMESSAGE:\n{message}")
    explicit = mentioned_job_numbers(message)
    try:
        output, result = generate_structured(
            llm,
            model=model,
            system=PROMPT_PATH.read_text(),
            user=user,
            schema=RouteOutput,
            repair_attempts=repair_attempts,
        )
    except (LLMError, StructuredOutputError):
        # Without a rewrite, "what about there?" finds nothing; prepending the previous
        # question is a crude but useful stand-in for resolving the reference.
        query = f"{previous_question} {message}" if previous_question else message
        return Route(
            intent="document",
            job_numbers=sorted(n for n in explicit if n in jobs),
            search_query=query[-MAX_QUERY_CHARS:],
            fallback=True,
        )
    numbers = sorted({n for n in [*output.job_numbers, *explicit] if n in jobs})
    query = output.search_query.strip()[:MAX_QUERY_CHARS] or message[:MAX_QUERY_CHARS]
    return Route(
        intent=output.intent, job_numbers=numbers, search_query=query, fallback=False, llm=result
    )
