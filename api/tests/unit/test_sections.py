from app.ingestion.clean import clean_text
from app.ingestion.sections import sectionize
from tests.support.samples import JOB_TEXT, RESUME_TEXT


def test_resume_sections_in_order() -> None:
    text = clean_text([RESUME_TEXT])
    names = [s.name for s in sectionize(text, "resume")]
    assert names == ["header", "summary", "experience", "skills", "education"]


def test_job_sections_split_requirements_from_nice_to_have() -> None:
    text = clean_text([JOB_TEXT])
    by_name = {s.name: s.text for s in sectionize(text, "job")}
    assert "Kubernetes" in by_name["requirements"]
    assert "Terraform" not in by_name["requirements"]
    assert by_name["nice_to_have"] == "- Terraform"
    assert "Mentor" in by_name["responsibilities"]


def test_offsets_index_into_cleaned_text() -> None:
    text = clean_text([RESUME_TEXT])
    for s in sectionize(text, "resume"):
        assert s.text in text[s.start : s.end]


def test_bullet_mentioning_a_keyword_is_not_a_heading() -> None:
    text = "Requirements\n- Experience with Kubernetes\n- Experience leading teams"
    sections = sectionize(text, "job")
    assert [s.name for s in sections] == ["requirements"]
    assert "Kubernetes" in sections[0].text


def test_unknown_heading_text_stays_in_previous_section() -> None:
    text = "Experience\nAcme Corp\nHobbies\nChess"
    sections = sectionize(text, "resume")
    assert [s.name for s in sections] == ["experience"]
    assert "Chess" in sections[0].text


def test_colon_headings_and_case_insensitive() -> None:
    text = "REQUIREMENTS:\n- Python\nWHAT YOU'LL DO:\n- Build things"
    assert [s.name for s in sectionize(text, "job")] == ["requirements", "responsibilities"]
