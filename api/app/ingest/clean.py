"""Normalise raw page texts into one clean string.

Known limitation: de-hyphenation joins 'state-\\nof-the-art' wrongly; accepted, rare in resumes.
"""

import re
import unicodedata

_PAGE_NUMBER = re.compile(r"^(page\s*)?\d+(\s*(of|/)\s*\d+)?$", re.IGNORECASE)
_BULLET = re.compile(r"^[ \t]*[•▪◦●·‣–—*][ \t]+", re.MULTILINE)
_HYPHEN_BREAK = re.compile(r"(\w)-\n([a-z])")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MAX_REPEAT_LINE_CHARS = 80


def strip_repeated_lines(pages: list[str]) -> list[str]:
    """Drop short lines that appear on every page (running headers/footers) and page numbers."""
    line_sets = [{ln.strip() for ln in p.splitlines() if ln.strip()} for p in pages]
    repeated: set[str] = set()
    if len(pages) >= 3:
        repeated = {
            ln for ln in set.intersection(*line_sets) if len(ln) <= _MAX_REPEAT_LINE_CHARS
        }
    cleaned: list[str] = []
    for page in pages:
        kept = [
            ln
            for ln in page.splitlines()
            if ln.strip() not in repeated and not _PAGE_NUMBER.match(ln.strip())
        ]
        cleaned.append("\n".join(kept))
    return cleaned


def clean_text(pages: list[str]) -> str:
    text = "\n\n".join(strip_repeated_lines(pages))
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    text = _CONTROL.sub("", text)
    text = _HYPHEN_BREAK.sub(r"\1\2", text)
    text = _BULLET.sub("- ", text)
    text = "\n".join(re.sub(r" {2,}", " ", ln).strip() for ln in text.split("\n"))
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()
