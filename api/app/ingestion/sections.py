"""Split cleaned text into labelled sections by detecting headings.

Deliberately rule-based: deterministic, testable, and free. Unknown headings are NOT guessed;
their text stays in the previous section. Later steps use these sections as chunk boundaries.
"""

from app.documents.schemas import DocumentKind, Section

# Ordered: the first rule whose keyword appears in the heading wins.
_RESUME_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("summary", ("summary", "profile", "objective", "about me")),
    ("projects", ("project",)),
    ("experience", ("experience", "employment", "work history")),
    ("skills", ("skill", "technologies", "tech stack", "competenc")),
    ("education", ("education", "academic")),
    ("certifications", ("certification", "license")),
    ("other", ("award", "publication", "language", "interest", "volunteer")),
]

_JOB_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("nice_to_have", ("nice to have", "nice-to-have", "preferred", "bonus", "a plus")),
    (
        "requirements",
        ("requirement", "qualification", "what you'll need", "what you need", "what you bring",
         "must have", "must-have", "you have", "required skills"),
    ),
    (
        "responsibilities",
        (
            "responsibilit", "what you'll do", "what you will do", "the role", "duties",
            "your impact",
        ),
    ),
    (
        "about",
        (
            "about", "benefit", "perk", "we offer", "what we offer", "company", "why join",
            "who we are",
        ),
    ),
]

_PREAMBLE = {"resume": "header", "job": "about"}
_MAX_HEADING_WORDS = 4
_MAX_HEADING_WORDS_WITH_COLON = 7


def _classify_heading(line: str, kind: DocumentKind) -> str | None:
    stripped = line.strip().lstrip("#").strip()
    if not stripped or stripped.startswith("- ") or stripped.endswith("."):
        return None
    has_colon = stripped.endswith(":")
    label = stripped.rstrip(":").strip().lower().replace("’", "'")
    words = len(label.split())
    limit = _MAX_HEADING_WORDS_WITH_COLON if has_colon else _MAX_HEADING_WORDS
    if words == 0 or words > limit:
        return None
    rules = _RESUME_RULES if kind == "resume" else _JOB_RULES
    for name, keywords in rules:
        if any(k in label for k in keywords):
            return name
    return None


def sectionize(text: str, kind: DocumentKind) -> list[Section]:
    sections: list[Section] = []
    name, heading = _PREAMBLE[kind], None
    body: list[str] = []
    body_start = 0
    offset = 0

    def flush(end: int) -> None:
        content = "\n".join(body).strip()
        if content:
            sections.append(
                Section(name=name, heading=heading, text=content, start=body_start, end=end)
            )

    for line in text.split("\n"):
        line_end = offset + len(line)
        detected = _classify_heading(line, kind)
        if detected is not None:
            flush(offset)
            name, heading = detected, line.strip().rstrip(":").strip()
            body, body_start = [], line_end + 1
        else:
            body.append(line)
        offset = line_end + 1
    flush(len(text))
    return sections
