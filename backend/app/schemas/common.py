"""Schemas shared across domains."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

Confidence = Literal["high", "medium", "low"]


class SourceRef(BaseModel):
    """Points at the exact place in a PDF that a value came from."""

    chunk_id: str
    document_id: str
    company: str
    fiscal_year: int
    page: int
    bbox: list[float] | None = None
    quote: str
