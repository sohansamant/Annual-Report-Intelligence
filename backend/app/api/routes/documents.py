"""Document listing, upload and ingestion status."""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, File, Query, UploadFile

from app.schemas import Document, IngestionStatus, UploadResponse
from app.services import document_service

router = APIRouter(prefix="/documents", tags=["documents"])


@router.get("", response_model=list[Document])
async def list_documents(
    company: str | None = Query(default=None),
    fiscal_year: int | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[Document]:
    return await document_service.list_documents(
        company=company, fiscal_year=fiscal_year, limit=limit, offset=offset
    )


@router.get("/{document_id}", response_model=Document)
async def get_document(document_id: str) -> Document:
    return await document_service.get_document(document_id)


@router.get("/{document_id}/status", response_model=IngestionStatus)
async def ingestion_status(document_id: str) -> IngestionStatus:
    """Poll target for the Documents tab progress bar."""
    return await document_service.get_ingestion_status(document_id)


@router.post("", response_model=UploadResponse, status_code=201)
async def upload_document(
    background: BackgroundTasks,
    file: UploadFile = File(...),
    company: str | None = Query(default=None),
    fiscal_year: int | None = Query(default=None),
    force: bool = Query(default=False, description="Re-ingest even if already indexed"),
) -> UploadResponse:
    """Stream a PDF to disk and queue it for ingestion in the background."""
    return await document_service.upload_document(
        file, background, company=company, fiscal_year=fiscal_year, force=force
    )
