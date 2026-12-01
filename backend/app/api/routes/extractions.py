"""Pre-extracted datapoints: FTE figures and sustainability targets."""
from __future__ import annotations

from fastapi import APIRouter, Query

from app.schemas import (
    DocumentExtractions,
    ExtractionRules,
    ExtractionRunResponse,
    FTEDatapoint,
    SustainabilityTarget,
)
from app.services import extraction_service

router = APIRouter(prefix="/extractions", tags=["extractions"])


@router.get("/fte", response_model=list[FTEDatapoint])
async def list_fte(
    company: str | None = Query(default=None),
    fiscal_year: int | None = Query(default=None),
    document_id: str | None = Query(default=None),
    primary_only: bool = Query(default=False),
) -> list[FTEDatapoint]:
    return await extraction_service.list_fte(
        company=company,
        fiscal_year=fiscal_year,
        document_id=document_id,
        primary_only=primary_only,
    )


@router.get("/sustainability", response_model=list[SustainabilityTarget])
async def list_targets(
    company: str | None = Query(default=None),
    fiscal_year: int | None = Query(default=None),
    document_id: str | None = Query(default=None),
    category: str | None = Query(default=None),
) -> list[SustainabilityTarget]:
    return await extraction_service.list_targets(
        company=company, fiscal_year=fiscal_year, document_id=document_id, category=category
    )


@router.get("/rules", response_model=ExtractionRules)
async def extraction_rules() -> ExtractionRules:
    """The disambiguation rules, exposed so the UI can display them verbatim."""
    return extraction_service.EXTRACTION_RULES


@router.post("/{document_id}/run", response_model=ExtractionRunResponse)
async def run_extraction(
    document_id: str,
    force: bool = Query(
        default=False, description="Re-run even if the extraction version is unchanged"
    ),
) -> ExtractionRunResponse:
    """Extract a document's datapoints on demand."""
    return await extraction_service.run_extraction(document_id, force=force)


@router.get("/{document_id}", response_model=DocumentExtractions)
async def extractions_for_document(document_id: str) -> DocumentExtractions:
    return await extraction_service.get_for_document(document_id)
