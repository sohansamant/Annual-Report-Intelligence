"""At-ingest extraction of the datapoints the brief names.

Pipeline for one document:

    chunks → candidate selection → LLM → verbatim validator → Postgres

"""

from app.extract.runner import (
    ExtractionResult,
    compute_extraction_version,
    extract_document,
    mark_primary,
)
from app.extract.validator import locate, normalise, value_supported_by

__all__ = [
    "ExtractionResult",
    "compute_extraction_version",
    "extract_document",
    "locate",
    "mark_primary",
    "normalise",
    "value_supported_by",
]
