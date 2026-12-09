"""Shapes for chat: what the router and answer LLMs return, and what the API returns."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.documents.schemas import DocumentKind

Intent = Literal["fit", "interview_prep", "document", "chitchat", "off_topic"]

# --- LLM output ----------------------------------------------------------------------------


class RouteOutput(BaseModel):
    intent: Intent
    job_numbers: list[int] = Field(
        default_factory=list, description="Job slots the message is about; empty = all/none"
    )
    search_query: str = Field(description="Standalone search query for the documents")


class Citation(BaseModel):
    source: str = Field(description='Excerpt id, e.g. "E2"')
    quote: str = Field(description="Exact words copied from that excerpt")


class AnswerOutput(BaseModel):
    answer: str = Field(description="Markdown answer; cite claims like [E2]")
    citations: list[Citation]


# --- API -----------------------------------------------------------------------------------


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(max_length=1000)

    @field_validator("content")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("message must not be blank")
        return v.strip()


class CitationOut(BaseModel):
    ref: str
    quote: str
    chunk_id: UUID
    document_id: UUID
    document_title: str
    kind: DocumentKind
    job_number: int | None
    section: str


class MessageOut(BaseModel):
    id: UUID
    role: Literal["user", "assistant"]
    content: str
    citations: list[CitationOut]
    grounded: bool | None  # assistant only: is the answer backed by checked evidence?
    trace: dict[str, Any] | None  # assistant only: route, retrieval, models, timings
    created_at: datetime


class ConversationOut(BaseModel):
    id: UUID
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]


class Exchange(BaseModel):
    user: MessageOut
    assistant: MessageOut
