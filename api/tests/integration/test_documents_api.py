from fastapi.testclient import TestClient

from tests.support.samples import JOB_TEXT, RESUME_TEXT, make_docx, make_pdf


def _upload_text(client: TestClient, kind: str, text: str, title: str | None = None):  # type: ignore[no-untyped-def]
    data = {"kind": kind, "text": text}
    if title:
        data["title"] = title
    return client.post("/documents", data=data)


def test_upload_resume_pdf_and_read_back_with_sections(client: TestClient) -> None:
    pdf = make_pdf([RESUME_TEXT.splitlines()])
    r = client.post("/documents", data={"kind": "resume"}, files={"file": ("jane.pdf", pdf)})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["kind"] == "resume" and body["job_number"] is None and body["title"] == "jane.pdf"

    detail = client.get(f"/documents/{body['id']}").json()
    assert "Kafka" in detail["text"]
    assert {"experience", "skills"} <= {s["name"] for s in detail["sections"]}


def test_upload_docx_job(client: TestClient) -> None:
    docx = make_docx(JOB_TEXT.splitlines())
    r = client.post("/documents", data={"kind": "job"}, files={"file": ("job.docx", docx)})
    assert r.status_code == 201, r.text
    assert r.json()["job_number"] == 1


def test_jobs_get_slots_and_freed_slot_is_reused(client: TestClient) -> None:
    ids = []
    for i in range(3):
        r = _upload_text(client, "job", f"{JOB_TEXT}\nVariant {i}")
        assert r.json()["job_number"] == i + 1
        ids.append(r.json()["id"])
    assert client.delete(f"/documents/{ids[1]}").status_code == 204
    r = _upload_text(client, "job", f"{JOB_TEXT}\nVariant new")
    assert r.json()["job_number"] == 2


def test_sixth_job_is_rejected(client: TestClient) -> None:
    for i in range(5):
        assert _upload_text(client, "job", f"{JOB_TEXT}\nVariant {i}").status_code == 201
    assert _upload_text(client, "job", f"{JOB_TEXT}\nVariant 6").status_code == 409


def test_new_resume_replaces_old(client: TestClient) -> None:
    _upload_text(client, "resume", RESUME_TEXT)
    _upload_text(client, "resume", RESUME_TEXT + "\nCertifications\nAWS SAA")
    resumes = [d for d in client.get("/documents").json() if d["kind"] == "resume"]
    assert len(resumes) == 1
    assert "AWS" in client.get(f"/documents/{resumes[0]['id']}").json()["text"]


def test_duplicate_is_rejected(client: TestClient) -> None:
    assert _upload_text(client, "job", JOB_TEXT).status_code == 201
    assert _upload_text(client, "job", JOB_TEXT).status_code == 409


def test_requires_exactly_one_of_file_or_text(client: TestClient) -> None:
    assert client.post("/documents", data={"kind": "job"}).status_code == 422
    r = client.post(
        "/documents",
        data={"kind": "job", "text": JOB_TEXT},
        files={"file": ("a.txt", b"x" * 100)},
    )
    assert r.status_code == 422


def test_rejects_too_little_text_and_bad_type_and_oversize(client: TestClient) -> None:
    assert _upload_text(client, "resume", "hi").status_code == 422
    bad = client.post("/documents", data={"kind": "resume"}, files={"file": ("a.exe", b"MZ")})
    assert bad.status_code == 415
    big = client.post(
        "/documents",
        data={"kind": "resume"},
        files={"file": ("a.txt", b"a" * (5 * 1024 * 1024 + 1))},
    )
    assert big.status_code == 413


def test_get_and_delete_unknown_id_404(client: TestClient) -> None:
    missing = "00000000-0000-0000-0000-000000000000"
    assert client.get(f"/documents/{missing}").status_code == 404
    assert client.delete(f"/documents/{missing}").status_code == 404


def test_default_title_from_first_line_for_pasted_text(client: TestClient) -> None:
    r = _upload_text(client, "job", JOB_TEXT)
    assert r.json()["title"] == "Data Platform Engineer at Globex"


# --- extraction ---------------------------------------------------------------------------

import json  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from tests.support.fakes import FakeLLM  # noqa: E402

_JOB_REPLY = json.dumps(
    {
        "title": "Data Platform Engineer",
        "requirements": [
            {"text": "5+ years Python", "priority": "must", "category": "experience_years",
             "skill": "Python", "min_years": 5, "quote": "5+ years of Python"},
            {"text": "Terraform", "priority": "nice", "category": "technical_skill",
             "skill": "Terraform", "min_years": None, "quote": "Terraform"},
        ],
    }
)


def _configure_llm(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("EXTRACT_MODEL", "vendor/model:free")
    get_settings.cache_clear()


def test_job_upload_extracts_requirements_in_background(client, set_llm, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _configure_llm(monkeypatch)
    set_llm(FakeLLM(_JOB_REPLY))
    r = _upload_text(client, "job", JOB_TEXT)
    assert r.json()["status"] == "processing"

    detail = client.get(f"/documents/{r.json()['id']}").json()
    assert detail["status"] == "ready"
    assert [q["priority"] for q in detail["requirements"]] == ["must", "nice"]
    assert all(q["quote_verified"] for q in detail["requirements"])


def test_resume_upload_stores_profile(client, set_llm, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _configure_llm(monkeypatch)
    set_llm(FakeLLM(json.dumps({"skills": ["Python", "Kafka"], "roles": [{"title": "Senior Engineer"}]})))
    r = _upload_text(client, "resume", RESUME_TEXT)
    detail = client.get(f"/documents/{r.json()['id']}").json()
    assert detail["status"] == "ready"
    assert detail["profile"]["skills"] == ["Python", "Kafka"]


def test_failed_extraction_marks_document_failed_with_reason(client, set_llm, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _configure_llm(monkeypatch)
    set_llm(FakeLLM("not json at all"))
    r = _upload_text(client, "job", JOB_TEXT)
    detail = client.get(f"/documents/{r.json()['id']}").json()
    assert detail["status"] == "failed" and "valid output" in detail["error"]


def test_malformed_model_slug_is_reported_not_crashed(client, set_llm, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("EXTRACT_MODEL", "google/x:freegoogle/x:free")
    get_settings.cache_clear()
    set_llm(FakeLLM(_JOB_REPLY))
    r = _upload_text(client, "job", JOB_TEXT)
    detail = client.get(f"/documents/{r.json()['id']}").json()
    assert detail["status"] == "failed" and "valid OpenRouter model slug" in detail["error"]


def test_re_extract_requires_llm_and_known_document(client, set_llm, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    doc = _upload_text(client, "job", JOB_TEXT).json()["id"]
    assert client.post(f"/documents/{doc}/extract").status_code == 503  # no LLM configured

    _configure_llm(monkeypatch)
    set_llm(FakeLLM(_JOB_REPLY))
    assert client.post(f"/documents/{doc}/extract").status_code == 202
    assert client.get(f"/documents/{doc}").json()["status"] == "ready"
    missing = "00000000-0000-0000-0000-000000000000"
    assert client.post(f"/documents/{missing}/extract").status_code == 404


def test_re_extract_replaces_old_requirements(client, set_llm, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _configure_llm(monkeypatch)
    set_llm(FakeLLM(_JOB_REPLY))
    doc = _upload_text(client, "job", JOB_TEXT).json()["id"]
    client.post(f"/documents/{doc}/extract")
    assert len(client.get(f"/documents/{doc}").json()["requirements"]) == 2
