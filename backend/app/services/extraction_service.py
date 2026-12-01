"""Extraction queries and on-demand extraction runs."""
from __future__ import annotations

from app.core.exceptions import NotFoundError
from app.extract.runner import extract_document
from app.repositories import extraction_repository
from app.schemas import (
    PRIMARY_FTE_RULE,
    DocumentExtractions,
    ExtractionRules,
    ExtractionRunResponse,
    FTEDatapoint,
    SustainabilityTarget,
)

EXTRACTION_RULES = ExtractionRules(
    primary_fte_rule=PRIMARY_FTE_RULE,
    primary_fte_note=(
        "Where a report does not disclose a figure on this basis, no value is "
        "marked primary and every disclosed variant is shown instead."
    ),
    verbatim_rule=(
        "Every row's quote was located character-for-character in the parsed "
        "source passage before the row was stored. Findings whose quote could "
        "not be found were discarded."
    ),
)


async def list_fte(
    *,
    company: str | None,
    fiscal_year: int | None,
    document_id: str | None,
    primary_only: bool,
) -> list[FTEDatapoint]:
    return await extraction_repository.list_fte(
        company=company,
        fiscal_year=fiscal_year,
        document_id=document_id,
        primary_only=primary_only,
    )


async def list_targets(
    *,
    company: str | None,
    fiscal_year: int | None,
    document_id: str | None,
    category: str | None,
) -> list[SustainabilityTarget]:
    return await extraction_repository.list_targets(
        company=company, fiscal_year=fiscal_year, document_id=document_id, category=category
    )


async def get_for_document(document_id: str) -> DocumentExtractions:
    extractions = await extraction_repository.get_for_document(document_id)
    if extractions is None:
        raise NotFoundError(f"No document with id {document_id!r}")
    return extractions


async def run_extraction(document_id: str, *, force: bool) -> ExtractionRunResponse:
    try:
        result = await extract_document(document_id, force=force)
    except ValueError as exc:
        raise NotFoundError(str(exc)) from exc

    return ExtractionRunResponse(
        document_id=result.document_id,
        fte=result.fte,
        sustainability_targets=result.targets,
        # `result.rejected` is a per-reason breakdown; the API reports the total.
        rejected=result.rejected_total,
        candidates_examined=result.candidates_examined,
        seconds=round(result.seconds, 1),
    )
