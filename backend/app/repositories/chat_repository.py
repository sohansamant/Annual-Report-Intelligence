"""Chat sessions and messages — persistence (repository layer)."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, func, select

from app.db import ChatMessage as MessageRow
from app.db import ChatSession as SessionRow
from app.db import session_scope
from app.schemas import ChatMessage, ChatScope, ChatSession, SourceRef, UnverifiedNumber

DEFAULT_TITLE = "New conversation"

def _now() -> datetime:
    return datetime.now(UTC)

def _to_session(row: SessionRow, message_count: int) -> ChatSession:
    return ChatSession(
        id=row.id,
        title=row.title,
        created_at=row.created_at,
        updated_at=row.updated_at,
        message_count=message_count,
    )

def _to_message(row: MessageRow) -> ChatMessage:
    return ChatMessage(
        id=row.id,
        session_id=row.session_id,
        role=row.role,
        content=row.content,
        created_at=row.created_at,
        citations=[SourceRef.model_validate(c) for c in row.citations or []],
        unverified_numbers=[
            UnverifiedNumber.model_validate(u) for u in row.unverified_numbers or []
        ],
        scope=ChatScope.model_validate(row.scope) if row.scope else None,
    )

async def create_session(title: str | None = None) -> ChatSession:
    session_id = f"sess_{uuid.uuid4().hex[:12]}"
    now = _now()
    async with session_scope() as db:
        row = SessionRow(
            id=session_id, title=title or DEFAULT_TITLE, created_at=now, updated_at=now
        )
        db.add(row)
    return ChatSession(id=session_id, title=title or DEFAULT_TITLE, created_at=now, updated_at=now)

async def list_sessions() -> list[ChatSession]:
    async with session_scope() as db:
        counts = dict(
            (
                await db.execute(
                    select(MessageRow.session_id, func.count(MessageRow.id)).group_by(
                        MessageRow.session_id
                    )
                )
            ).all()
        )
        rows = (
            await db.execute(select(SessionRow).order_by(SessionRow.updated_at.desc()))
        ).scalars()
        return [_to_session(row, counts.get(row.id, 0)) for row in rows]

async def get_session(session_id: str) -> ChatSession | None:
    async with session_scope() as db:
        row = (
            await db.execute(select(SessionRow).where(SessionRow.id == session_id))
        ).scalar_one_or_none()
        if row is None:
            return None
        count = (
            await db.execute(
                select(func.count(MessageRow.id)).where(MessageRow.session_id == session_id)
            )
        ).scalar_one()
        return _to_session(row, count)

async def get_messages(session_id: str) -> list[ChatMessage]:
    async with session_scope() as db:
        rows = (
            await db.execute(
                select(MessageRow)
                .where(MessageRow.session_id == session_id)
                .order_by(MessageRow.ordinal)
            )
        ).scalars()
        return [_to_message(row) for row in rows]

async def append_message(
    session_id: str,
    role: str,
    content: str,
    citations: list[SourceRef] | None = None,
    unverified: list[UnverifiedNumber] | None = None,
    scope: ChatScope | None = None,
) -> ChatMessage:
    async with session_scope() as db:
        session = (
            await db.execute(select(SessionRow).where(SessionRow.id == session_id))
        ).scalar_one_or_none()
        if session is None:
            session = SessionRow(id=session_id, title=DEFAULT_TITLE)
            db.add(session)
            await db.flush()

        next_ordinal = (
            await db.execute(
                select(func.coalesce(func.max(MessageRow.ordinal), -1) + 1).where(
                    MessageRow.session_id == session_id
                )
            )
        ).scalar_one()

        row = MessageRow(
            id=f"msg_{uuid.uuid4().hex[:12]}",
            session_id=session_id,
            ordinal=next_ordinal,
            role=role,
            content=content,
            citations=[c.model_dump(mode="json") for c in citations or []],
            unverified_numbers=[u.model_dump(mode="json") for u in unverified or []],
            scope=scope.model_dump(mode="json") if scope else None,
            created_at=_now(),
        )
        db.add(row)

        session.updated_at = row.created_at
        if role == "user" and session.title == DEFAULT_TITLE:
            session.title = content[:60] + ("…" if len(content) > 60 else "")

        await db.flush()
        return _to_message(row)

async def reset() -> None:
    """Test hook."""
    async with session_scope() as db:
        await db.execute(delete(MessageRow))
        await db.execute(delete(SessionRow))
