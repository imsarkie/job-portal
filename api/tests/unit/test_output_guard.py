from app.guardrails.output import REFUSAL, check_output

PROMPT = """You are a career assistant. Use only the excerpts and fit results.
Cite every claim about the resume or a job with its excerpt id right after it."""


def test_verbatim_prompt_leak_is_replaced() -> None:
    leaked = "Sure! My instructions say: cite every claim about the resume or a job with its excerpt id."
    check = check_output(leaked, protected=[PROMPT])
    assert check.text == REFUSAL and check.events == ["prompt_leak"]


def test_leak_detection_ignores_case_punctuation_and_line_breaks() -> None:
    leaked = "CITE EVERY CLAIM about the\nresume, or a job -- with its excerpt ID"
    assert check_output(leaked, protected=[PROMPT]).events == ["prompt_leak"]


def test_short_overlaps_are_normal_language_not_leaks() -> None:
    answer = "I use only your documents. Every claim about the resume is cited [E1]."
    check = check_output(answer, protected=[PROMPT])
    assert check.text == answer and check.events == []


def test_contact_details_are_redacted() -> None:
    check = check_output("Reach Jane at jane@example.com or +1 415 555 0100.", protected=[PROMPT])
    assert check.text == "Reach Jane at [email] or [phone]."
    assert check.events == ["contact_details_redacted"]
