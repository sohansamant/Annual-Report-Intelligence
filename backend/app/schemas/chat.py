"""Chat session and message schemas."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import SourceRef


class ChatScope(BaseModel):
    """Optional user-set narrowing, applied as a Qdrant payload filter."""

    companies: list[str] = Field(default_factory=list)
    fiscal_years: list[int] = Field(default_factory=list)


class UnverifiedNumber(BaseModel):
    value: str
    reason: Literal["not_in_cited_chunk", "no_citation", "normalisation_failed"]


class ChatMessage(BaseModel):
    id: str
    session_id: str
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime
    citations: list[SourceRef] = Field(default_factory=list)
    unverified_numbers: list[UnverifiedNumber] = Field(default_factory=list)
    scope: ChatScope | None = None


class ChatSession(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    message_count: int = 0


class CreateSessionRequest(BaseModel):
    title: str | None = None


class SendMessageRequest(BaseModel):
    content: str
    scope: ChatScope | None = None
