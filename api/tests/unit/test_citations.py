from app.chat.citations import check_citations
from app.chat.schemas import Citation

EXCERPTS = {
    "E1": "Senior Engineer, Acme Corp (2021-2024)\n- Led migration of batch pipelines to Kafka",
    "E2": "- Kubernetes in production",
}


def _c(source: str, quote: str) -> Citation:
    return Citation(source=source, quote=quote)


def test_verified_citation_keeps_its_marker() -> None:
    check = check_citations("You led a Kafka migration [E1].", [_c("E1", "Led migration of batch pipelines")], EXCERPTS)
    assert check.text == "You led a Kafka migration [E1]."
    assert [(c.ref, c.quote) for c in check.citations] == [("E1", "Led migration of batch pipelines")]
    assert check.rejected == 0


def test_invented_quote_removes_marker_and_citation() -> None:
    check = check_citations("You ran Kubernetes [E1].", [_c("E1", "Ran Kubernetes clusters")], EXCERPTS)
    assert check.text == "You ran Kubernetes."
    assert check.citations == [] and check.rejected == 1


def test_unknown_source_is_rejected() -> None:
    check = check_citations("Claim [E9].", [_c("E9", "anything at all here")], EXCERPTS)
    assert check.text == "Claim." and check.rejected == 1


def test_marker_without_citation_is_removed() -> None:
    check = check_citations("Kafka [E1] and Kubernetes [E2].", [_c("E1", "Led migration of batch pipelines")], EXCERPTS)
    assert check.text == "Kafka [E1] and Kubernetes."


def test_grouped_markers_keep_only_verified_refs() -> None:
    citations = [_c("E1", "Led migration of batch pipelines"), _c("E2", "made up text here")]
    assert check_citations("Both [E1, E2].", citations, EXCERPTS).text == "Both [E1]."
    assert check_citations("Both [E1][E2].", citations, EXCERPTS).text == "Both [E1]."


def test_source_ids_are_normalised() -> None:
    check = check_citations("Kafka [E1].", [_c("[e1]", "Led migration of batch pipelines")], EXCERPTS)
    assert [c.ref for c in check.citations] == ["E1"]


def test_citations_are_ordered_by_first_appearance_and_deduplicated() -> None:
    citations = [_c("E2", "Kubernetes in production"), _c("E1", "Led migration"), _c("E1", "batch pipelines to Kafka")]
    check = check_citations("A [E1]. B [E2]. C [E1].", citations, EXCERPTS)
    assert [(c.ref, c.quote) for c in check.citations] == [("E1", "Led migration"), ("E2", "Kubernetes in production")]


def test_list_indentation_is_preserved_when_markers_are_removed() -> None:
    check = check_citations("- one [E9]\n  - nested [E1]", [_c("E1", "Led migration")], EXCERPTS)
    assert check.text == "- one\n  - nested [E1]"


def test_invisible_characters_cannot_hide_a_marker_from_the_check() -> None:
    answer = "Kafka [​E1] and Rust [​E9]."
    result = check_citations(
        answer, [Citation(source="E1", quote="built Kafka")], {"E1": "built Kafka pipelines"}
    )
    assert result.text == "Kafka [E1] and Rust."
