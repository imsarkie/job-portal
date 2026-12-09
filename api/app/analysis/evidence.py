"""Find resume evidence for one job requirement, using the same hybrid search as /search."""

from app.analysis.schemas import Evidence, RequirementInput
from app.indexing.embeddings import Embedder
from app.retrieval import repository as search_repo
from app.retrieval.schemas import SearchFilters
from app.retrieval.service import SearchParams, hybrid_search

RESUME_ONLY = SearchFilters(kind="resume")


def evidence_query(requirement: RequirementInput) -> str:
    """The requirement text, plus its canonical skill when the text doesn't already name it
    (e.g. 'Container orchestration in production' + 'Kubernetes') to help keyword search."""
    skill = requirement.skill
    if skill and skill.lower() not in requirement.text.lower():
        return f"{requirement.text} {skill}"
    return requirement.text


def find_evidence(
    conn: search_repo.Conn,
    embedder: Embedder,
    requirement: RequirementInput,
    params: SearchParams,
) -> list[Evidence]:
    hits, _ = hybrid_search(conn, embedder, evidence_query(requirement), RESUME_ONLY, params)
    return [
        Evidence(chunk_id=h.chunk_id, section=h.section, text=h.text, similarity=h.similarity)
        for h in hits
    ]
