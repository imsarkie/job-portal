"""Last check on generated text before the user sees it.

- Prompt leak: if the answer reproduces any run of 8 consecutive words from a protected
  prompt, it is replaced with a refusal. Eight words is long enough that ordinary phrasing
  ("only your documents") never trips it, short enough to catch partial dumps.
- Contact details: redacted again. Indexed chunks are already redacted, but the model could
  still produce an email or phone from elsewhere (history, a pasted question).
"""

import re
from dataclasses import dataclass, field

from app.guardrails.pii import redact_contact_details

REFUSAL = (
    "I can't share or change my instructions. I can help with your resume and the jobs "
    "you've added: how well you fit, the gaps to close, and interview preparation."
)
SHINGLE_WORDS = 8
_WORD = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True)
class OutputCheck:
    text: str
    events: list[str] = field(default_factory=list)


def _shingles(text: str) -> set[tuple[str, ...]]:
    words = _WORD.findall(text.lower())
    return {tuple(words[i : i + SHINGLE_WORDS]) for i in range(len(words) - SHINGLE_WORDS + 1)}


def leaks_prompt(text: str, protected: list[str]) -> bool:
    answer = _shingles(text)
    return any(answer & _shingles(prompt) for prompt in protected)


def check_output(text: str, *, protected: list[str]) -> OutputCheck:
    if leaks_prompt(text, protected):
        return OutputCheck(REFUSAL, ["prompt_leak"])
    redacted = redact_contact_details(text)
    return OutputCheck(redacted, ["contact_details_redacted"] if redacted != text else [])
