"""Structure-aware chunking: sections -> retrieval units.

Rules (each one is a decision documented in the README):
- Resume Experience / Projects: one chunk per role or project ("entry"), so evidence stays
  attached to where and when it happened.
- Job Requirements / Nice to have / Responsibilities: one chunk per bullet. Each bullet is a
  separate claim that a question can target ("do they need Kubernetes?").
- Everything else: consecutive units packed up to MAX_CHUNK_CHARS, never cutting a line.
- Every chunk gets a context prefix (where it came from) in `embed_text`, because a bare bullet
  like "Built CI pipelines" loses its meaning once cut out of the document.

Known limitation: a wrapped bullet line that starts with a capital letter is read as a new
entry header. Lowercase continuations are handled.
"""

from dataclasses import dataclass

from app.documents.schemas import DocumentKind, Section
from app.guardrails.pii import redact_contact_details

MAX_CHUNK_CHARS = 1200

PER_BULLET_SECTIONS = {"requirements", "nice_to_have", "responsibilities"}
PER_ENTRY_SECTIONS = {"experience", "projects"}

SECTION_LABELS = {
    "header": "Profile",
    "summary": "Summary",
    "experience": "Experience",
    "projects": "Projects",
    "skills": "Skills",
    "education": "Education",
    "certifications": "Certifications",
    "other": "Other",
    "about": "About",
    "requirements": "Requirements",
    "nice_to_have": "Nice to have",
    "responsibilities": "Responsibilities",
}


@dataclass(frozen=True)
class Chunk:
    position: int
    section: str
    heading: str | None
    text: str  # redacted chunk text, shown and cited
    embed_text: str  # prefix + text, embedded and keyword-indexed
    start: int  # span in the document text
    end: int


@dataclass(frozen=True)
class _Line:
    start: int
    end: int
    text: str

    @property
    def is_bullet(self) -> bool:
        return self.text.startswith("- ")


# A "unit" is the smallest thing we never split: a bullet with its wrapped lines, or a paragraph.
_Unit = list[_Line]


def chunk_document(
    text: str,
    kind: DocumentKind,
    sections: list[Section],
    *,
    title: str,
    job_number: int | None,
) -> list[Chunk]:
    source = "Resume" if kind == "resume" else f"Job #{job_number}: {title}"
    spans: list[tuple[Section, list[_Line], str]] = []  # (section, lines, extra prefix)

    for section in sections:
        units = _units(_lines(text, section.start, section.end))
        if not units:
            continue
        if section.name in PER_BULLET_SECTIONS:
            groups = [(u, "") for u in units]
        elif section.name in PER_ENTRY_SECTIONS:
            groups = [(sum(entry, []), _entry_header(entry)) for entry in _entries(units)]
        else:
            groups = [(sum(g, []), "") for g in _pack(units)]
        for lines, extra in groups:
            for piece in _split_oversized(lines):
                spans.append((section, piece, extra))

    chunks: list[Chunk] = []
    for position, (section, lines, extra) in enumerate(spans):
        start, end = lines[0].start, lines[-1].end
        body = redact_contact_details(text[start:end])
        label = SECTION_LABELS.get(section.name, section.name)
        prefix = " › ".join(p for p in (source, label, extra) if p)
        chunks.append(
            Chunk(
                position=position,
                section=section.name,
                heading=section.heading,
                text=body,
                embed_text=f"{prefix}\n{body}",
                start=start,
                end=end,
            )
        )
    return chunks


def _lines(text: str, start: int, end: int) -> list[_Line]:
    """Lines inside [start, end) with absolute offsets; blank lines kept as separators."""
    out: list[_Line] = []
    offset = start
    for raw in text[start:end].split("\n"):
        stripped = raw.strip()
        lead = len(raw) - len(raw.lstrip())
        out.append(_Line(offset + lead, offset + lead + len(stripped), stripped))
        offset += len(raw) + 1
    return out


def _units(lines: list[_Line]) -> list[_Unit]:
    units: list[_Unit] = []
    current: _Unit = []
    for line in lines:
        if not line.text:  # blank line ends the unit
            if current:
                units.append(current)
            current = []
            continue
        starts_new = (
            not current
            or line.is_bullet
            or (current[0].is_bullet and not line.text[0].islower())  # header after bullets
        )
        if starts_new and current:
            units.append(current)
            current = []
        current.append(line)
    if current:
        units.append(current)
    return units


def _entries(units: list[_Unit]) -> list[list[_Unit]]:
    """Group units into entries: a non-bullet header unit followed by its bullets."""
    entries: list[list[_Unit]] = []
    for unit in units:
        new_entry = not unit[0].is_bullet and (not entries or entries[-1][-1][0].is_bullet)
        if new_entry or not entries:
            entries.append([unit])
        else:
            entries[-1].append(unit)
    return entries


def _entry_header(entry: list[_Unit]) -> str:
    first = entry[0]
    return "" if first[0].is_bullet else " ".join(line.text for line in first)[:120]


def _size(lines: list[_Line]) -> int:
    return lines[-1].end - lines[0].start


def _pack(units: list[_Unit]) -> list[list[_Unit]]:
    groups: list[list[_Unit]] = []
    for unit in units:
        if groups and _size(sum(groups[-1], []) + unit) <= MAX_CHUNK_CHARS:
            groups[-1].append(unit)
        else:
            groups.append([unit])
    return groups


def _split_oversized(lines: list[_Line]) -> list[list[_Line]]:
    """Split a too-long group at line boundaries; a single too-long line at whitespace."""
    if _size(lines) <= MAX_CHUNK_CHARS:
        return [lines]
    pieces: list[list[_Line]] = []
    current: list[_Line] = []
    for line in lines:
        for part in _split_line(line):
            if current and part.end - current[0].start > MAX_CHUNK_CHARS:
                pieces.append(current)
                current = []
            current.append(part)
    if current:
        pieces.append(current)
    return pieces


def _split_line(line: _Line) -> list[_Line]:
    parts: list[_Line] = []
    start, text = line.start, line.text
    while len(text) > MAX_CHUNK_CHARS:
        cut = text.rfind(" ", 0, MAX_CHUNK_CHARS)
        cut = cut if cut > 0 else MAX_CHUNK_CHARS
        parts.append(_Line(start, start + cut, text[:cut]))
        rest = text[cut:]
        skipped = len(rest) - len(rest.lstrip())
        start, text = start + cut + skipped, rest.lstrip()
    parts.append(_Line(start, start + len(text), text))
    return parts
