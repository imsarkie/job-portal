from app.indexing.chunking import MAX_CHUNK_CHARS, Chunk, chunk_document
from app.ingestion.clean import clean_text
from app.ingestion.sections import sectionize
from tests.support.samples import JOB_TEXT, RESUME_TEXT

RESUME_TWO_ROLES = """Experience
Senior Engineer, Acme Corp (2021-2024)
- Led migration of batch pipelines to Kafka and
python services
- Built CI/CD with GitHub Actions
Engineer, Initech (2018-2021)
- Maintained billing APIs in Java

Skills
Python, SQL, Kafka
"""


def _chunks(text: str, kind: str = "resume", job_number: int | None = None) -> list[Chunk]:
    cleaned = clean_text([text])
    return chunk_document(
        cleaned, kind, sectionize(cleaned, kind), title="Data Platform Engineer", job_number=job_number  # type: ignore[arg-type]
    )


def test_one_chunk_per_role_with_role_in_prefix() -> None:
    exp = [c for c in _chunks(RESUME_TWO_ROLES) if c.section == "experience"]
    assert len(exp) == 2
    assert exp[0].embed_text.startswith("Resume › Experience › Senior Engineer, Acme Corp (2021-2024)")
    assert "Kafka" in exp[0].text and "Java" not in exp[0].text
    assert exp[1].embed_text.startswith("Resume › Experience › Engineer, Initech (2018-2021)")


def test_lowercase_wrapped_line_stays_with_its_bullet() -> None:
    first_role = _chunks(RESUME_TWO_ROLES)[0]
    assert "Kafka and\npython services" in first_role.text


def test_job_requirements_are_one_chunk_per_bullet_with_job_prefix() -> None:
    reqs = [c for c in _chunks(JOB_TEXT, "job", job_number=2) if c.section == "requirements"]
    assert [c.text for c in reqs] == [
        "- 5+ years of Python",
        "- Experience with Kafka",
        "- Kubernetes in production",
    ]
    assert reqs[0].embed_text == "Job #2: Data Platform Engineer › Requirements\n- 5+ years of Python"


def test_offsets_point_at_the_chunk_in_the_document() -> None:
    cleaned = clean_text([RESUME_TEXT])
    for c in chunk_document(cleaned, "resume", sectionize(cleaned, "resume"), title="t", job_number=None):
        if "[email]" not in c.text:
            assert cleaned[c.start : c.end] == c.text


def test_contact_details_are_redacted_but_offsets_kept() -> None:
    header = _chunks(RESUME_TEXT)[0]
    assert header.section == "header"
    assert "jane@example.com" not in header.text and "[email]" in header.text


def test_positions_are_sequential_and_sections_covered() -> None:
    chunks = _chunks(RESUME_TEXT)
    assert [c.position for c in chunks] == list(range(len(chunks)))
    assert {c.section for c in chunks} == {"header", "summary", "experience", "skills", "education"}


def test_long_section_is_packed_into_chunks_under_the_limit() -> None:
    paragraphs = "\n\n".join(f"Paragraph {i} " + "word " * 60 for i in range(12))
    chunks = [c for c in _chunks(f"Summary\n{paragraphs}") if c.section == "summary"]
    assert len(chunks) > 1
    assert all(len(c.text) <= MAX_CHUNK_CHARS for c in chunks)


def test_single_overlong_line_is_split_at_whitespace() -> None:
    chunks = [c for c in _chunks("Summary\n" + "lorem " * 500) if c.section == "summary"]
    assert len(chunks) >= 2
    assert all(len(c.text) <= MAX_CHUNK_CHARS and not c.text.endswith("lor") for c in chunks)


def test_empty_document_sections_produce_no_chunks() -> None:
    assert chunk_document("", "resume", [], title="t", job_number=None) == []
