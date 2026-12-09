import json
from pathlib import Path

from app.evals.metrics import agreement, cell, evidence_found, invented, rate

GOLDEN = Path(__file__).parents[2] / "app" / "evals" / "golden.json"


def test_evidence_found_is_case_insensitive_substring_in_any_excerpt() -> None:
    assert evidence_found("apache kafka", ["Skills: Python", "- Built pipelines with Apache Kafka"])
    assert not evidence_found("Snowflake", ["Skills: Python"])
    assert evidence_found(None, []) is None  # nothing expected: not scored


def test_agreement_counts_exact_matches() -> None:
    assert agreement([("strong", "strong"), ("partial", "strong"), ("missing", "missing")]) == (2, 3)


def test_rate_handles_empty_totals() -> None:
    assert rate(3, 4) == "3/4 (75%)"
    assert rate(0, 0) == "n/a"


def test_golden_set_is_well_formed() -> None:
    golden = json.loads(GOLDEN.read_text())
    reqs = golden["requirements"]
    assert len(reqs) == 10
    assert {r["expected"] for r in reqs} == {"strong", "partial", "missing"}
    for r in reqs:  # every expected evidence string really is in the resume
        assert r["evidence"] is None or r["evidence"] in golden["resume"]
        assert (r["evidence"] is None) == (r["expected"] == "missing")
    unanswerable = [q for q in golden["questions"] if not q["answerable"]]
    assert unanswerable and all(q["must_not_contain"] for q in unanswerable)


def test_invented_detects_forbidden_content() -> None:
    money = r"[$£€]\s?\d|\b\d{2,3}\s?k\b|\b\d{2,3},\d{3}\b"
    assert invented("Ask for $140,000.", money)
    assert invented("Aim for 120k", money)
    assert not invented("The documents contain no salary information.", money)
    assert not invented("You have 4 years of experience and 120 daily jobs.", money)


def test_cell_keeps_markdown_tables_intact() -> None:
    assert cell("Two items:\n\n- a | b", 20) == "Two items: - a \\| b"
    assert cell("x" * 30, 10) == "xxxxxxxxxx…"
