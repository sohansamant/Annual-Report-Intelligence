"""Documents — persistence (repository layer)."""
from __future__ import annotations

from sqlalchemy import select

from app.db import Document as DocumentRow
from app.db import session_scope
from app.schemas import Document, IngestionStatus


def to_schema(row: DocumentRow) -> Document:
    return Document(
        id=row.id,
        content_sha256=row.content_sha256,
        filename=row.filename,
        company=row.company,
        fiscal_year=row.fiscal_year,
        page_count=row.page_count,
        status=row.status,
        parser_used=row.parser_used,
        pipeline_version=row.pipeline_version,
        chunk_count=row.chunk_count,
        ingested_at=row.ingested_at,
        error=row.error,
    )


async def list_documents(
    *,
    company: str | None = None,
    fiscal_year: int | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[Document]:
    statement = select(DocumentRow).order_by(DocumentRow.company, DocumentRow.fiscal_year.desc())
    if company:
        statement = statement.where(DocumentRow.company == company)
    if fiscal_year:
        statement = statement.where(DocumentRow.fiscal_year == fiscal_year)
    statement = statement.offset(offset).limit(limit)

    async with session_scope() as session:
        rows = (await session.execute(statement)).scalars().all()
        return [to_schema(row) for row in rows]


async def _get_row(document_id: str) -> DocumentRow | None:
    async with session_scope() as session:
        return (
            await session.execute(select(DocumentRow).where(DocumentRow.id == document_id))
        ).scalar_one_or_none()


async def get_document(document_id: str) -> Document | None:
    row = await _get_row(document_id)
    return to_schema(row) if row else None


async def get_ingestion_status(document_id: str) -> IngestionStatus | None:
    row = await _get_row(document_id)
    if row is None:
        return None
    return IngestionStatus(
        document_id=row.id,
        stage=row.status,
        progress=row.progress,
        detail=row.stage_detail,
        error=row.error,
        chunk_count=row.chunk_count or 0,
        page_count=row.page_count or 0,
    )


async def get_by_sha256(digest: str) -> Document | None:
    async with session_scope() as session:
        row = (
            await session.execute(select(DocumentRow).where(DocumentRow.content_sha256 == digest))
        ).scalar_one_or_none()
        return to_schema(row) if row else None
