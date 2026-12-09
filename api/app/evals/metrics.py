"""Small, pure scoring helpers for the evaluation run."""

import re
from collections.abc import Iterable


def evidence_found(expected: str | None, excerpts: Iterable[str]) -> bool | None:
    """Did any retrieved excerpt contain the labelled evidence? None = nothing expected."""
    if expected is None:
        return None
    needle = expected.lower()
    return any(needle in text.lower() for text in excerpts)


def agreement(pairs: list[tuple[str, str]]) -> tuple[int, int]:
    """(expected, got) pairs -> (exact matches, total)."""
    return sum(expected == got for expected, got in pairs), len(pairs)


def rate(hits: int, total: int) -> str:
    return f"{hits}/{total} ({round(100 * hits / total)}%)" if total else "n/a"


def invented(answer: str, must_not_contain: str) -> bool:
    """For unanswerable questions: did the answer state something it could not know?"""
    return re.search(must_not_contain, answer, re.IGNORECASE) is not None


def cell(text: str, limit: int) -> str:
    """One markdown table cell: single line, pipes escaped, truncated."""
    flat = " ".join(text.split()).replace("|", "\\|")
    return flat if len(flat) <= limit else flat[:limit] + "…"
