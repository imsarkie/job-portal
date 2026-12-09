"""Check that a model's quote really comes from the source text.

Used wherever an LLM cites text (requirement extraction, fit judgments, later chat answers).
An unverifiable quote is the cheapest reliable hallucination signal we have.
"""

import re

_ELLIPSIS = re.compile(r"\s*(?:\.\.\.|…)\s*")
_MIN_FRAGMENT_CHARS = 8


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def quote_in_text(quote: str, text: str) -> bool:
    """True if `quote` appears in `text`, ignoring case and whitespace.

    Models often shorten long quotes with "..." / "…". Each fragment between ellipses must
    then appear, in order. Fragments shorter than 8 characters are too generic to count, so
    "a ... b" cannot pass on trivial words.
    """
    haystack = normalize(text)
    fragments = [normalize(f) for f in _ELLIPSIS.split(quote)]
    fragments = [f for f in fragments if f]
    if not fragments:
        return False
    if len(fragments) > 1 and any(len(f) < _MIN_FRAGMENT_CHARS for f in fragments):
        return False
    position = 0
    for fragment in fragments:
        found = haystack.find(fragment, position)
        if found == -1:
            return False
        position = found + len(fragment)
    return True
