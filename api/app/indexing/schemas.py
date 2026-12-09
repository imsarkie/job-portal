from uuid import UUID

from pydantic import BaseModel


class ChunkOut(BaseModel):
    """A stored chunk as the API returns it (no vector: it is large and useless to the UI)."""

    id: UUID
    position: int
    section: str
    heading: str | None
    text: str
    embed_text: str
    start: int
    end: int
    embed_model: str
