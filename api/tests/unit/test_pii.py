import pytest

from app.guardrails.pii import redact_contact_details


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Mail jane.doe+cv@example.co.uk today", "Mail [email] today"),
        ("Call +44 20 7946 0958", "Call [phone]"),
        ("Call (415) 555-0132", "Call [phone]"),
        ("linkedin.com/in/janedoe", "[link]"),
        ("See https://github.com/jane/repo for code", "See [link] for code"),
    ],
)
def test_redacts_contact_details(text: str, expected: str) -> None:
    assert redact_contact_details(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Senior Engineer (2021-2024)",
        "Jan 2019 - Dec 2021",
        "Reduced latency by 35% across 1200 services",
        "Python 3.12, Postgres 16",
    ],
)
def test_leaves_dates_and_numbers_alone(text: str) -> None:
    assert redact_contact_details(text) == text
