import pytest

from app.core.errors import DocumentRejected
from app.ingestion.parse import parse_upload
from tests.support.samples import make_docx, make_pdf


def test_parses_text_pdf_per_page() -> None:
    pages = parse_upload("cv.pdf", make_pdf([["Page one text"], ["Page two text"]]), max_pages=10)
    assert len(pages) == 2
    assert "Page one text" in pages[0]
    assert "Page two text" in pages[1]


def test_pdf_page_limit() -> None:
    with pytest.raises(DocumentRejected, match="limit"):
        parse_upload("cv.pdf", make_pdf([["a"], ["b"], ["c"]]), max_pages=2)


def test_parses_docx_paragraphs_and_tables() -> None:
    data = make_docx(["Intro paragraph"], table_rows=[["Skill", "Python"]])
    [text] = parse_upload("cv.docx", data, max_pages=10)
    assert "Intro paragraph" in text
    assert "Skill | Python" in text


def test_parses_txt_with_cp1252_fallback() -> None:
    [text] = parse_upload("cv.txt", "café – résumé".encode("cp1252"), max_pages=10)
    assert "café" in text


@pytest.mark.parametrize("name", ["cv.exe", "cv", "cv.png"])
def test_rejects_unsupported_types(name: str) -> None:
    with pytest.raises(DocumentRejected) as exc:
        parse_upload(name, b"x", max_pages=10)
    assert exc.value.status_code == 415


def test_rejects_fake_pdf_and_fake_docx() -> None:
    with pytest.raises(DocumentRejected):
        parse_upload("cv.pdf", b"not a pdf", max_pages=10)
    with pytest.raises(DocumentRejected):
        parse_upload("cv.docx", b"not a zip", max_pages=10)
