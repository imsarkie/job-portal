from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.documents.schemas import MAX_JOBS, DocumentKind


class SearchFilters(BaseModel):
    """Exact metadata filters, applied in SQL (never left to the LLM to guess)."""

    model_config = ConfigDict(extra="forbid")

    kind: DocumentKind | None = None
    job_numbers: list[int] | None = Field(
        default=None, description="Only these job slots, e.g. [2]"
    )

    @field_validator("job_numbers")
    @classmethod
    def _valid_slots(cls, v: list[int] | None) -> list[int] | None:
        if v is not None and any(n < 1 or n > MAX_JOBS for n in v):
            raise ValueError(f"job numbers must be between 1 and {MAX_JOBS}")
        return v


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(max_length=500)
    filters: SearchFilters = Field(default_factory=SearchFilters)
    top_k: int | None = Field(None, ge=1, le=20)

    @field_validator("query")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("query must not be blank")
        return v.strip()


class SearchHit(BaseModel):
    chunk_id: UUID
    document_id: UUID
    document_title: str
    kind: DocumentKind
    job_number: int | None
    section: str
    heading: str | None
    text: str
    start: int
    end: int
    score: float = Field(description="Fused RRF score; only meaningful for ordering")
    similarity: float | None = Field(description="Cosine similarity, if the vector search saw it")
    vector_rank: int | None = Field(description="Rank in vector results (after the floor)")
    keyword_rank: int | None = Field(description="Rank in keyword results")


class SearchResponse(BaseModel):
    query: str
    hits: list[SearchHit]
    timings_ms: dict[str, int]
