"""Extracted datapoints — persistence (repository layer)."""
from __future__ import annotations

from sqlalchemy import select

from app.db import Document as DocumentRow
from app.db import FteDatapoint as FteRow
from app.db import SustainabilityTarget as TargetRow
from app.db import session_scope
from app.schemas import DocumentExtractions, FTEDatapoint, SourceRef, SustainabilityTarget


def _source(row: FteRow | TargetRow) -> SourceRef:
    return SourceRef(
        chunk_id=row.chunk_id or "",
        document_id=row.document_id,
        company=row.company,
        fiscal_year=row.fiscal_year,
        page=row.page,
        bbox=row.bbox,
        quote=row.quote,
    )


def to_fte(row: FteRow) -> FTEDatapoint:
    return FTEDatapoint(
        id=row.id,
        document_id=row.document_id,
        company=row.company,
        fiscal_year=row.fiscal_year,
        value_verbatim=row.value_verbatim,
        value_numeric=row.value_numeric,
        measure=row.measure,
        population_label=row.population_label,
        basis=row.basis,
        scope=row.scope,
        segment_label=row.segment_label,
        employment_type=row.employment_type,
        as_of_date=row.period_label,
        is_primary=row.is_primary,
        confidence=row.confidence,
        verified=row.verified,
        source=_source(row),
    )


def to_target(row: TargetRow) -> SustainabilityTarget:
    return SustainabilityTarget(
        id=row.id,
        document_id=row.document_id,
        company=row.company,
        fiscal_year=row.fiscal_year,
        metric=row.metric,
        metric_category=row.metric_category,
        target_value_verbatim=row.target_value_verbatim,
        target_value_numeric=row.target_value_numeric,
        unit=row.unit,
        direction=row.direction,
        baseline_year=row.baseline_year,
        baseline_value_verbatim=row.baseline_value_verbatim,
        target_year=row.target_year,
        scope_boundary=row.scope_boundary,
        status_verbatim=row.status_verbatim,
        confidence=row.confidence,
        verified=row.verified,
        source=_source(row),
    )


async def list_fte(
    *,
    company: str | None = None,
    fiscal_year: int | None = None,
    document_id: str | None = None,
    primary_only: bool = False,
) -> list[FTEDatapoint]:
    stmt = select(FteRow)
    if company:
        stmt = stmt.where(FteRow.company == company)
    if fiscal_year:
        stmt = stmt.where(FteRow.fiscal_year == fiscal_year)
    if document_id:
        stmt = stmt.where(FteRow.document_id == document_id)
    if primary_only:
        stmt = stmt.where(FteRow.is_primary.is_(True))
    stmt = stmt.order_by(
        FteRow.company,
        FteRow.fiscal_year.desc(),
        FteRow.is_primary.desc(),
        FteRow.value_numeric.desc().nullslast(),
    )
    async with session_scope() as session:
        return [to_fte(row) for row in (await session.execute(stmt)).scalars()]


async def list_targets(
    *,
    company: str | None = None,
    fiscal_year: int | None = None,
    document_id: str | None = None,
    category: str | None = None,
) -> list[SustainabilityTarget]:
    stmt = select(TargetRow)
    if company:
        stmt = stmt.where(TargetRow.company == company)
    if fiscal_year:
        stmt = stmt.where(TargetRow.fiscal_year == fiscal_year)
    if document_id:
        stmt = stmt.where(TargetRow.document_id == document_id)
    if category:
        stmt = stmt.where(TargetRow.metric_category == category)
    stmt = stmt.order_by(
        TargetRow.company,
        TargetRow.fiscal_year.desc(),
        TargetRow.metric_category,
        TargetRow.target_year.asc().nullslast(),
    )
    async with session_scope() as session:
        return [to_target(row) for row in (await session.execute(stmt)).scalars()]


async def get_for_document(document_id: str) -> DocumentExtractions | None:
    async with session_scope() as session:
        document = (
            await session.execute(select(DocumentRow).where(DocumentRow.id == document_id))
        ).scalar_one_or_none()
        if document is None:
            return None

        fte = (
            await session.execute(
                select(FteRow)
                .where(FteRow.document_id == document_id)
                .order_by(FteRow.is_primary.desc(), FteRow.value_numeric.desc().nullslast())
            )
        ).scalars()
        targets = (
            await session.execute(
                select(TargetRow)
                .where(TargetRow.document_id == document_id)
                .order_by(TargetRow.metric_category, TargetRow.target_year.asc().nullslast())
            )
        ).scalars()

        return DocumentExtractions(
            document_id=document_id,
            company=document.company,
            fiscal_year=document.fiscal_year,
            fte=[to_fte(row) for row in fte],
            sustainability_targets=[to_target(row) for row in targets],
            extraction_version=document.extraction_version,
            rejected_findings=document.extraction_rejected,
        )
