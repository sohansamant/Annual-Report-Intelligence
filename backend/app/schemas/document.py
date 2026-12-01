"""Document and ingestion schemas."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

IngestStage = Literal[
    "queued", "parsing", "chunking", "embedding", "extracting", "ready", "failed"
]


class Document(BaseModel):
    id: str
    content_sha256: str
    filename: str
    company: str
    fiscal_year: int
    page_count: int
    status: IngestStage
    parser_used: str
    pipeline_version: str
    chunk_count: int = 0
    ingested_at: datetime | None = None
    error: str | None = None


class IngestJob(BaseModel):
    job_id: str
    document_id: str
    stage: IngestStage
    progress: float = Field(ge=0.0, le=1.0)
    detail: str = ""
    error: str | None = None


class IngestionStatus(BaseModel):
    """Poll target for the Documents tab progress bar."""

    document_id: str
    stage: str
    progress: float | None = None
    detail: str | None = None
    error: str | None = None
    chunk_count: int = 0
    page_count: int = 0


class UploadResponse(BaseModel):
    document: Document
    job_id: str | None = None
    already_ingested: bool = False
