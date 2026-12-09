import pytest

from app.guardrails.grounding import quote_in_text

SOURCE = "Senior Engineer, Acme Corp\n- Led migration of batch pipelines to Kafka and Python services"


@pytest.mark.parametrize(
    "quote",
    [
        "Led migration of batch pipelines",
        "led   MIGRATION of batch\npipelines",  # case and whitespace ignored
        "Led migration ... to Kafka and Python services",  # ellipsis, fragments in order
        "Senior Engineer, Acme Corp … Kafka and Python services",
    ],
)
def test_accepts_real_quotes(quote: str) -> None:
    assert quote_in_text(quote, SOURCE)


@pytest.mark.parametrize(
    "quote",
    [
        "",
        "   ",
        "Led migration of streaming pipelines",  # paraphrase
        "Kafka and Python services ... Led migration",  # fragments out of order
        "Led ... Kafka",  # fragments too short to be evidence
        "...",
    ],
)
def test_rejects_invented_paraphrased_or_trivial_quotes(quote: str) -> None:
    assert not quote_in_text(quote, SOURCE)
