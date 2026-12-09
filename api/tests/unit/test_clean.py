from app.ingestion.clean import clean_text, strip_repeated_lines


def test_normalises_bullets_and_whitespace() -> None:
    out = clean_text(["•   Built   things\n▪ Shipped\t stuff\n\n\n\nEnd"])
    assert out == "- Built things\n- Shipped stuff\n\nEnd"


def test_rejoins_hyphenated_line_breaks() -> None:
    assert clean_text(["devel-\nopment of pipelines"]) == "development of pipelines"


def test_strips_page_numbers() -> None:
    assert clean_text(["Hello\nPage 1 of 2"]) == "Hello"


def test_removes_headers_repeated_on_every_page() -> None:
    pages = [f"Jane Doe - CV\nbody {i}" for i in range(3)]
    assert strip_repeated_lines(pages) == [f"body {i}" for i in range(3)]


def test_keeps_repeated_lines_when_fewer_than_three_pages() -> None:
    pages = ["Jane Doe - CV\na", "Jane Doe - CV\nb"]
    assert strip_repeated_lines(pages) == pages


def test_removes_control_characters() -> None:
    assert clean_text(["a\x00b\x07c"]) == "abc"
