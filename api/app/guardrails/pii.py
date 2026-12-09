"""Redact contact details from text before it is indexed or sent to an LLM.

Scope is deliberately narrow: emails, URLs and phone numbers. Names are not redacted (they are
hard to detect reliably and carry little risk inside the user's own workspace).
"""

import re

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
_URL = re.compile(r"\b(?:https?://|www\.)\S+|\b(?:linkedin|github)\.com/\S+", re.IGNORECASE)
# Candidate phone: digits with common separators. Confirmed by digit count below, so date
# ranges like "2021-2024" (8 digits) are left alone.
_PHONE_CANDIDATE = re.compile(r"\+?\(?\d[\d\s().-]{6,}\d")
_MIN_PHONE_DIGITS, _MAX_PHONE_DIGITS = 9, 15


def _phone(match: re.Match[str]) -> str:
    digits = sum(ch.isdigit() for ch in match.group())
    return "[phone]" if _MIN_PHONE_DIGITS <= digits <= _MAX_PHONE_DIGITS else match.group()


def redact_contact_details(text: str) -> str:
    text = _EMAIL.sub("[email]", text)
    text = _URL.sub("[link]", text)
    return _PHONE_CANDIDATE.sub(_phone, text)
