from app.documents.job_form import compose_job_text, description_of, requirements_from_text


def test_composed_text_yields_the_requirements_with_their_priority() -> None:
    text = compose_job_text(
        title="Requirements Engineer",
        company="Initech",
        description="Own our delivery platform.",
        must_have=["5+ years of Python", "Kubernetes  in\nproduction"],
        nice_to_have=["Terraform"],
    )
    reqs = requirements_from_text(text)
    assert [(r.text, r.priority) for r in reqs] == [
        ("5+ years of Python", "must"),
        ("Kubernetes in production", "must"),
        ("Terraform", "nice"),
    ]
    assert all(r.quote_verified and r.quote in text for r in reqs)
    assert text.startswith("Position: Requirements Engineer at Initech.")


def test_removed_instructions_never_become_requirements() -> None:
    text = (
        "Requirements\n- [removed: text addressed to an AI]\n"
        "- Go. [removed: text addressed to an AI]"
    )
    assert [r.text for r in requirements_from_text(text)] == ["Go."]


def test_description_drops_the_requirement_sections() -> None:
    text = (
        "Platform Engineer\nWe run payments.\n\nResponsibilities\n- Keep it up\n\n"
        "Requirements\n- Go\n\nNice to have\n- Rust"
    )
    description = description_of(text)
    assert "We run payments." in description and "Keep it up" in description
    assert "Go" not in description.split() and "Rust" not in description
