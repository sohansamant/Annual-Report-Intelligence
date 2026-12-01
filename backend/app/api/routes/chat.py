"""Chat sessions and SSE token streaming."""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.core.sse import sse_response
from app.schemas import ChatMessage, ChatSession, CreateSessionRequest, SendMessageRequest
from app.services import chat_service

router = APIRouter(prefix="/chat", tags=["chat"])


@router.get("/sessions", response_model=list[ChatSession])
async def list_sessions() -> list[ChatSession]:
    return await chat_service.list_sessions()


@router.post("/sessions", response_model=ChatSession, status_code=201)
async def create_session(body: CreateSessionRequest | None = None) -> ChatSession:
    return await chat_service.create_session(body.title if body else None)


@router.get("/sessions/{session_id}/messages", response_model=list[ChatMessage])
async def get_messages(session_id: str) -> list[ChatMessage]:
    return await chat_service.get_messages(session_id)


@router.post("/sessions/{session_id}/messages", response_class=StreamingResponse)
async def send_message(session_id: str, body: SendMessageRequest) -> StreamingResponse:
    """Ask a question; the answer streams back as Server-Sent Events."""
    events = await chat_service.start_turn(session_id, body.content, body.scope)
    return sse_response(events)
