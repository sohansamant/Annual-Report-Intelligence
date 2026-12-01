"""Health-check schema."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    version: str
    environment: str
    llm_provider: str
    llm_model: str | None
    embedding_provider: str
    embedding_model: str | None
    parser: str
    parser_ready: bool
    parser_detail: str
    database: str
    vector_store: dict[str, Any]
    data_source: str
    retrieval_connected: bool
    reranker: dict[str, Any]
