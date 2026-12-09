"""Scripted LLM roles shared by end-to-end tests: extractor, judge, router, answerer."""

import json
import re
from collections.abc import Callable
from typing import Any

from tests.support.fakes import ScriptedLLM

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


def make_llm(
    judge: Any = honest_judge,
    route: Callable[[str], str] | None = None,
    answer: Callable[[str], str] | None = None,
) -> ScriptedLLM:
    def handler(system: str, user: str) -> str:
        if "hiring requirements" in system:
            return json.dumps({"title": "Data Platform Engineer", "requirements": REQUIREMENTS})
        if "structured profile" in system:
            return json.dumps({"skills": ["Python", "Kafka"], "roles": []})
        if "assess whether" in system:
            return str(judge(user))
        if "You route messages" in system and route:
            return route(user)
        if "You are a career assistant" in system and answer:
            return answer(user)
        raise AssertionError(f"unexpected prompt: {system[:60]}")

    return ScriptedLLM(handler)
