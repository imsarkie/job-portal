"""End-to-end fit analysis with a scripted LLM playing extractor and judge.

With the fake embedder only keyword search finds evidence, so the outcome is predictable:
Python and Kafka appear in the resume, Kubernetes and Terraform do not.
"""

import json
import re
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from tests.support.fakes import ScriptedLLM
from tests.support.samples import JOB_TEXT, RESUME_TEXT

REQUIREMENTS = [
    {"text": "5+ years of Python", "priority": "must", "category": "experience_years",
     "skill": "Python", "min_years": 5, "quote": "5+ years of Python"},
    {"text": "Experience with Kafka", "priority": "must", "category": "technical_skill",
     "skill": "Kafka", "min_years": None, "quote": "Experience with Kafka"},
    {"text": "Kubernetes in production", "priority": "must", "category": "technical_skill",
     "skill": "Kubernetes", "min_years": None, "quote": "Kubernetes in production"},
    {"text": "Terraform", "priority": "nice", "category": "technical_skill",
     "skill": "Terraform", "min_years": None, "quote": "Terraform"},
]


def honest_judge(user: str) -> str:
    """Strong for every requirement that has excerpts, quoting the first excerpt line."""
    assessments = []
    for block in re.split(r"\n(?=REQUIREMENT )", user):
        number = re.search(r"REQUIREMENT (\d+)", block)
        excerpt = re.search(r"Excerpt \d+a .*?:\n\s+(.+)", block)
        if number and excerpt:
            assessments.append({"requirement": int(number.group(1)), "verdict": "strong",
                                "quote": excerpt.group(1).strip(), "reason": "Shown in resume."})
    return json.dumps({"assessments": assessments})


def make_llm(judge: Any = honest_judge) -> ScriptedLLM:
    def handler(system: str, user: str) -> str:
        if "hiring requirements" in system:
            return json.dumps({"title": "Data Platform Engineer", "requirements": REQUIREMENTS})
        if "structured profile" in system:
            return json.dumps({"skills": ["Python", "Kafka"], "roles": []})
        if "assess whether" in system:
            return str(judge(user))
        raise AssertionError(f"unexpected prompt: {system[:60]}")

    return ScriptedLLM(handler)


@pytest.fixture
def llm_on(set_llm, monkeypatch):  # type: ignore[no-untyped-def]
    monkeypatch.setenv("EXTRACT_MODEL", "vendor/extract:free")
    monkeypatch.setenv("JUDGE_MODEL", "vendor/judge:free")
    get_settings.cache_clear()

    def _on(llm: ScriptedLLM | None = None) -> ScriptedLLM:
        llm = llm or make_llm()
        set_llm(llm)
        return llm

    return _on


def _upload(client: TestClient, kind: str, text: str) -> str:
    r = client.post("/documents", data={"kind": kind, "text": text})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def test_full_analysis_scores_in_code_from_verified_verdicts(client: TestClient, llm_on) -> None:  # type: ignore[no-untyped-def]
    llm_on()
    _upload(client, "resume", RESUME_TEXT)
    job = _upload(client, "job", JOB_TEXT)

    started = client.post(f"/jobs/{job}/analysis")
    assert started.status_code == 202 and started.json()["status"] == "processing"

    a = client.get(f"/jobs/{job}/analysis").json()
    assert a["status"] == "ready", a["error"]
    verdicts = {m["requirement_text"]: m["verdict"] for m in a["matches"]}
    assert verdicts == {
        "5+ years of Python": "strong",
        "Experience with Kafka": "strong",
        "Kubernetes in production": "missing",  # no evidence retrieved: no LLM call needed
        "Terraform": "missing",
    }
    # (3*1 + 3*1 + 3*0 + 1*0) / (3+3+3+1) = 60
    assert a["score"] == 60 and a["must_have_gaps"] == 1
    assert a["breakdown"]["must"] == {"strong": 2, "partial": 0, "missing": 1}
    assert a["model"] == "vendor/judge:free" and a["prompt_version"] == "judge_fit.v1"
    python = next(m for m in a["matches"] if m["skill"] == "Python")
    assert python["quote_verified"] and python["evidence"]


def test_invented_quotes_are_demoted_and_lower_the_score(client: TestClient, llm_on) -> None:  # type: ignore[no-untyped-def]
    def liar(user: str) -> str:
        n = len(re.findall(r"REQUIREMENT \d+", user))
        return json.dumps({"assessments": [
            {"requirement": i, "verdict": "strong", "quote": "World-class expert in everything",
             "reason": "Perfect fit."} for i in range(1, n + 1)]})

    llm_on(make_llm(liar))
    _upload(client, "resume", RESUME_TEXT)
    job = _upload(client, "job", JOB_TEXT)
    client.post(f"/jobs/{job}/analysis")

    a = client.get(f"/jobs/{job}/analysis").json()
    assert a["score"] == 0
    assert all(m["verdict"] == "missing" for m in a["matches"])
    assert any(m["demoted"] for m in a["matches"])


def test_overview_lists_one_summary_per_analysed_job(client: TestClient, llm_on) -> None:  # type: ignore[no-untyped-def]
    llm_on()
    _upload(client, "resume", RESUME_TEXT)
    job = _upload(client, "job", JOB_TEXT)
    client.post(f"/jobs/{job}/analysis")
    client.post(f"/jobs/{job}/analysis")  # re-run replaces, never duplicates
    overview = client.get("/analyses").json()
    assert [(o["job_number"], o["score"]) for o in overview] == [(1, 60)]


def test_reprocessing_the_job_or_resume_invalidates_the_analysis(client: TestClient, llm_on) -> None:  # type: ignore[no-untyped-def]
    llm_on()
    resume = _upload(client, "resume", RESUME_TEXT)
    job = _upload(client, "job", JOB_TEXT)

    client.post(f"/jobs/{job}/analysis")
    client.post(f"/documents/{job}/process")
    assert client.get(f"/jobs/{job}/analysis").status_code == 404

    client.post(f"/jobs/{job}/analysis")
    client.post(f"/documents/{resume}/process")
    assert client.get(f"/jobs/{job}/analysis").status_code == 404


def test_replacing_the_resume_deletes_analyses(client: TestClient, llm_on) -> None:  # type: ignore[no-untyped-def]
    llm_on()
    _upload(client, "resume", RESUME_TEXT)
    job = _upload(client, "job", JOB_TEXT)
    client.post(f"/jobs/{job}/analysis")
    _upload(client, "resume", RESUME_TEXT + "\nCertifications\nAWS SAA")
    assert client.get(f"/jobs/{job}/analysis").status_code == 404


def test_preconditions_give_clear_errors(client: TestClient, llm_on) -> None:  # type: ignore[no-untyped-def]
    missing = "00000000-0000-0000-0000-000000000000"
    job = _upload(client, "job", JOB_TEXT)  # no LLM yet -> no requirements extracted

    r = client.post(f"/jobs/{job}/analysis")
    assert r.status_code == 503 and "LLM" in r.json()["detail"]

    llm_on()
    assert client.post(f"/jobs/{missing}/analysis").status_code == 404
    r = client.post(f"/jobs/{job}/analysis")
    assert r.status_code == 409 and "resume" in r.json()["detail"]

    resume = _upload(client, "resume", RESUME_TEXT)
    assert client.post(f"/jobs/{resume}/analysis").status_code == 404  # not a job
    r = client.post(f"/jobs/{job}/analysis")
    assert r.status_code == 409 and "No requirements" in r.json()["detail"]

    assert client.get(f"/jobs/{missing}/analysis").status_code == 404


def test_llm_failure_marks_analysis_failed(client: TestClient, llm_on) -> None:  # type: ignore[no-untyped-def]
    llm_on(make_llm(lambda user: "this is not json"))
    _upload(client, "resume", RESUME_TEXT)
    job = _upload(client, "job", JOB_TEXT)
    client.post(f"/jobs/{job}/analysis")
    a = client.get(f"/jobs/{job}/analysis").json()
    assert a["status"] == "failed" and a["error"].startswith("Analysis failed")
