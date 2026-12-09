"""HTTP endpoints for conversations and chat turns."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response

from app.chat import repository as chat_repo
from app.chat.schemas import AskRequest, ConversationDetail, ConversationOut, Exchange
from app.chat.service import AnswerFailed, ask
from app.core.config import Settings, get_settings
from app.core.db import get_conn
from app.core.errors import PreconditionFailed
from app.indexing.embeddings import Embedder, get_embedder
from app.llm.client import LLM
from app.llm.factory import get_llm

router = APIRouter(prefix="/conversations", tags=["chat"])

Conn = Annotated[Any, Depends(get_conn)]


@router.post("", response_model=ConversationOut, status_code=201)
def create(conn: Conn) -> dict[str, Any]:
    row = chat_repo.create_conversation(conn)
    conn.commit()
    return row


@router.get("", response_model=list[ConversationOut])
def list_all(conn: Conn) -> list[dict[str, Any]]:
    return chat_repo.list_conversations(conn)


@router.get("/{conversation_id}", response_model=ConversationDetail)
def get(conversation_id: UUID, conn: Conn) -> dict[str, Any]:
    row = chat_repo.get_conversation(conn, conversation_id)
    if row is None:
        raise HTTPException(404, "Conversation not found.")
    return {**row, "messages": chat_repo.list_messages(conn, conversation_id)}


@router.delete("/{conversation_id}", status_code=204)
def delete(conversation_id: UUID, conn: Conn) -> Response:
    if not chat_repo.delete_conversation(conn, conversation_id):
        raise HTTPException(404, "Conversation not found.")
    conn.commit()
    return Response(status_code=204)


@router.post("/{conversation_id}/messages", response_model=Exchange)
def send(
    conversation_id: UUID,
    body: AskRequest,
    conn: Conn,
    llm: Annotated[LLM | None, Depends(get_llm)],
    embedder: Annotated[Embedder, Depends(get_embedder)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    """Run one chat turn synchronously and return the stored question and answer."""
    try:
        user, assistant = ask(
            conn, conversation_id, body.content, llm=llm, embedder=embedder, settings=settings
        )
    except PreconditionFailed as exc:
        raise HTTPException(exc.status_code, exc.reason) from exc
    except AnswerFailed as exc:
        raise HTTPException(502, f"The answer model failed, please retry. ({exc})") from exc
    conn.commit()
    return {"user": user, "assistant": assistant}
