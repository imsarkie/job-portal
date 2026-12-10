"""Check the answer's citations in code and remove the ones that do not hold up.

The answer cites like "You led a Kafka migration [E2]." and lists {source: "E2", quote: ...}.
A citation counts only if its quote really appears in excerpt E2. Markers in the text that
point to no verified citation are removed, so the user never sees a fake source.
"""

import re
from dataclasses import dataclass

from app.chat.schemas import Citation
from app.guardrails.grounding import quote_in_text
from app.guardrails.injection import strip_hidden

# [E1]  [E1, E2]  [E1; E2]  (adjacent [E1][E2] are matched one by one)
_MARKER = re.compile(r"[ \t]*\[\s*(E\d+(?:\s*[,;]\s*E\d+)*)\s*\]", re.IGNORECASE)
_REF = re.compile(r"E\d+", re.IGNORECASE)


@dataclass(frozen=True)
class CheckedCitation:
    ref: str
    quote: str


@dataclass(frozen=True)
class CitationCheck:
    text: str
    citations: list[CheckedCitation]  # verified, in order of first mention
    rejected: int  # citations dropped because the quote or source did not check out


def _ref(source: str) -> str:
    found = _REF.search(source)
    return found.group(0).upper() if found else source.strip()


def check_citations(
    answer: str, citations: list[Citation], excerpts: dict[str, str]
) -> CitationCheck:
    verified: dict[str, str] = {}  # ref -> first verified quote
    rejected = 0
    for citation in citations:
        ref = _ref(citation.source)
        source_text = excerpts.get(ref)
        if source_text is not None and quote_in_text(citation.quote, source_text):
            verified.setdefault(ref, citation.quote)
        else:
            rejected += 1

    # Some models put zero-width characters inside "[E1]", which would hide it from the check.
    answer, _ = strip_hidden(answer)

    def keep_verified(match: re.Match[str]) -> str:
        refs = [r.upper() for r in _REF.findall(match.group(1))]
        kept = "".join(f"[{r}]" for r in dict.fromkeys(refs) if r in verified)
        return f" {kept}" if kept else ""

    text = _MARKER.sub(keep_verified, answer)
    order = list(dict.fromkeys(re.findall(r"\[(E\d+)\]", text)))
    order += [r for r in verified if r not in order]  # cited but never marked: still a source
    return CitationCheck(
        text=text.strip(),
        citations=[CheckedCitation(ref=r, quote=verified[r]) for r in order],
        rejected=rejected,
    )
