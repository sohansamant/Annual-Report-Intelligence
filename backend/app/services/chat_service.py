"""Chat sessions and SSE answer streaming."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator

from app.core.exceptions import BadRequestError, NotFoundError
from app.core.sse import format_event
from app.repositories import chat_repository
from app.schemas import ChatMessage, ChatScope, ChatSession
from app.services import chat_engine

logger = logging.getLogger(__name__)


async def list_sessions() -> list[ChatSession]:
    return await chat_repository.list_sessions()


async def create_session(title: str | None) -> ChatSession:
    return await chat_repository.create_session(title)


async def get_messages(session_id: str) -> list[ChatMessage]:
    if await chat_repository.get_session(session_id) is None:
        raise NotFoundError(f"No session with id {session_id!r}")
    return await chat_repository.get_messages(session_id)


async def start_turn(
    session_id: str, content: str, scope: ChatScope | None
) -> AsyncIterator[str]:
    """Persist the user's question and return the SSE event stream for the answer."""
    question = content.strip()
    if not question:
        raise BadRequestError("Message content cannot be empty")

    # Read history *before* persisting the new turn, so the generator sees the
    # conversation as it stood when the question was asked.
    history = await chat_repository.get_messages(session_id)
    await chat_repository.append_message(session_id, "user", question, scope=scope)

    return _stream_answer(session_id, question, history, scope)


async def _stream_answer(
    session_id: str,
    question: str,
    history: list[ChatMessage],
    scope: ChatScope | None,
) -> AsyncIterator[str]:
    result = chat_engine.TurnResult()
    started = False

    try:
        async for text in chat_engine.stream_turn(question, history, scope, result):
            if not started:
                yield format_event("start", {})
                started = True
            yield format_event("token", {"text": text})

        message = await chat_repository.append_message(
            session_id,
            "assistant",
            result.answer,
            citations=result.citations,
            unverified=result.unverified,
            scope=result.scope,
        )

        yield format_event(
            "citations",
            {
                "citations": [c.model_dump(mode="json") for c in result.citations],
                "scope": result.scope.model_dump(mode="json") if result.scope else None,
            },
        )
        yield format_event(
            "validation",
            {"unverified_numbers": [u.model_dump(mode="json") for u in result.unverified]},
        )
        yield format_event("done", {"message_id": message.id})

    except asyncio.CancelledError:
        # Client navigated away mid-stream. Persist what was generated so the
        # history the user comes back to matches what they saw.
        if result.answer or started:
            await chat_repository.append_message(
                session_id,
                "assistant",
                result.answer,
                citations=result.citations,
                scope=result.scope,
            )
        raise

    except Exception as err:
        logger.exception("Chat turn failed")
        yield format_event("error", {"detail": friendly_error(err)})


def friendly_error(exc: Exception) -> str:
    """Turn a provider failure into something a user can act on."""
    text = str(exc)
    lowered = text.lower()
    if any(hint in lowered for hint in ("connect", "connection", "refused", "timeout")):
        return (
            "Could not reach the model provider. Check that it is running and that "
            f"LLM_HOST_URL is correct. ({exc.__class__.__name__}: {text[:200]})"
        )
    if "not found" in lowered or "no such model" in lowered:
        return f"The configured model is not installed on the provider. ({text[:200]})"
    return f"{exc.__class__.__name__}: {text[:300]}"
