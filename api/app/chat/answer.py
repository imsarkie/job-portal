"""Step 3 of a chat turn: answer from the numbered context, then check every citation."""

from dataclasses import dataclass
from pathlib import Path

from app.chat.citations import CitationCheck, check_citations
from app.chat.context import Excerpt, FitResult, excerpt_text, render_context
from app.chat.schemas import AnswerOutput
from app.llm.client import LLM, LLMResult
from app.llm.structured import generate_structured

ANSWER_PROMPT_VERSION = "answer.v1"
_PROMPTS = Path(__file__).parent.parent / "llm" / "prompts"
PROMPT_PATH = _PROMPTS / f"{ANSWER_PROMPT_VERSION}.md"


@dataclass(frozen=True)
class Answer:
    check: CitationCheck
    llm: LLMResult


def answer_question(
    llm: LLM,
    *,
    model: str,
    question: str,
    history: str,
    excerpts: list[Excerpt],
    fit: list[FitResult],
    repair_attempts: int = 2,
) -> Answer:
    user = (
        f"{render_context(excerpts, fit)}\n\n"
        f"CONVERSATION SO FAR:\n{history}\n\n"
        f"QUESTION:\n{question}"
    )
    output, result = generate_structured(
        llm,
        model=model,
        system=PROMPT_PATH.read_text(),
        user=user,
        schema=AnswerOutput,
        repair_attempts=repair_attempts,
    )
    check = check_citations(
        output.answer, output.citations, {e.ref: excerpt_text(e.hit) for e in excerpts}
    )
    return Answer(check=check, llm=result)
