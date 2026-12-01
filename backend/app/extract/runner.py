"""Per-document extraction: candidates → model → validator → Postgres. 
Runs as the last stage of ingestion.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import uuid
from dataclasses import dataclass, field

from sqlalchemy import delete, select

from app.core.config import get_settings
from app.db import Chunk as ChunkRow
from app.db import Document as DocumentRow
from app.db import FteDatapoint as FteRow
from app.db import SustainabilityTarget as TargetRow
from app.db import session_scope
from app.extract.candidates import Candidate, select_candidates
from app.extract.extractor import ValidatedFinding, extract_from_chunk
from app.extract.prompts import FTE_SYSTEM, PROMPT_VERSION, SUSTAINABILITY_SYSTEM
from app.extract.schemas import FteFindings, SustainabilityFindings
from app.models import getLLM

logger = logging.getLogger(__name__)

#: Stable namespace for deterministic extraction row IDs.
EXTRACTION_NAMESPACE = uuid.UUID("2c9a7e14-30bd-4f0e-8a5b-6b1c2f7d9e33")

#: Bumped when the extraction schema changes shape.
SCHEMA_VERSION = "1"

@dataclass(slots=True)
class ExtractionResult:
    document_id: str
    fte: int = 0
    targets: int = 0
    rejected: dict[str, int] = field(default_factory=dict)
    candidates_examined: int = 0
    seconds: float = 0.0

    @property
    def rejected_total(self) -> int:
        kept = {"value_dropped", "value_salvaged"}
        return sum(count for reason, count in self.rejected.items() if reason not in kept)


def compute_extraction_version() -> str:
    """Fingerprint of everything that decides what the extractor produces.
    """
    settings = get_settings()
    material = "|".join(
        [
            f"llm-{settings.llm_provider}-{settings.llm_model}",
            f"prompt-{PROMPT_VERSION}",
            f"schema-{SCHEMA_VERSION}",
            f"candidates-{settings.extract_max_candidates}",
        ]
    )
    return hashlib.sha256(material.encode()).hexdigest()[:16]


# Why the quote is part of the identity is a bug story worth knowing. Originally the ID was built from the finding’s labels only — metric, year, value, category. Then a report described the same target in two different sentences, with all four labels identical. Both findings hashed to the same ID, the insert failed on a duplicate primary key, and the entire document’s extraction was lost — after minutes of model time.
def _row_id(chunk_id: str, kind: str, identity: str, quote: str) -> str:
    """Deterministic row ID.
    """
    return str(uuid.uuid5(EXTRACTION_NAMESPACE, f"{chunk_id}:{kind}:{identity}:{quote}"))


def _unique_by_id(rows: list) -> list:
    """Drop rows sharing an id, keeping the first.
    """
    seen: set[str] = set()
    unique: list = []
    for row in rows:
        if row.id in seen:
            logger.warning("Dropping duplicate extraction row %s (chunk %s)", row.id, row.chunk_id)
            continue
        seen.add(row.id)
        unique.append(row)
    return unique


async def extract_document(
    document_id: str,
    *,
    force: bool = False,
    progress=None,
) -> ExtractionResult:
    """Extract FTE and sustainability datapoints for one ingested document."""
    settings = get_settings()
    started = asyncio.get_event_loop().time()
    version = compute_extraction_version()

    async with session_scope() as session:
        # Fetch ingested document from db
        document = (
            await session.execute(select(DocumentRow).where(DocumentRow.id == document_id))
        ).scalar_one_or_none()

        if document is None:
            raise ValueError(f"No document with id {document_id!r}")

        if document.extraction_version == version and not force:
            logger.info("%s already extracted at %s — no work to do", document.filename, version)
            return ExtractionResult(document_id=document_id, seconds=0.0)

        company, fiscal_year = document.company, document.fiscal_year
        chunks = list(
            (
                await session.execute(
                    select(ChunkRow)
                    .where(ChunkRow.document_id == document_id)
                    .order_by(ChunkRow.ordinal)
                )
            ).scalars()
        )

    if not chunks:
        raise ValueError(f"Document {document_id!r} has no chunks — ingest it first")

    async def report(detail: str, pct: float) -> None:
        logger.info("[extract %s] %s", document_id, detail)
        if progress:
            await progress("extracting", pct, detail)

    llm = getLLM()
    result = ExtractionResult(document_id=document_id)

    fte_candidates = await select_candidates(
        chunks, kind="fte", document_id=document_id, limit=settings.extract_max_candidates
    )

    target_candidates = await select_candidates(
        chunks,
        kind="sustainability",
        document_id=document_id,
        limit=settings.extract_max_candidates,
    )

    result.candidates_examined = len(fte_candidates) + len(target_candidates)

    await report(
        f"{len(fte_candidates)} FTE + {len(target_candidates)} sustainability candidates", 0.0
    )

    fte_rows = await _run_kind(
        llm,
        fte_candidates,
        kind="fte",
        system=FTE_SYSTEM,
        schema=FteFindings,
        value_field="value_verbatim",
        result=result,
        build=lambda c, f: _build_fte_row(c, f, document_id, company, fiscal_year),
        report=report,
        progress_base=0.0,
    )
    target_rows = await _run_kind(
        llm,
        target_candidates,
        kind="sustainability",
        system=SUSTAINABILITY_SYSTEM,
        schema=SustainabilityFindings,
        value_field=None,
        optional_value_fields=("target_value_verbatim", "baseline_value_verbatim"),
        result=result,
        build=lambda c, f: _build_target_row(c, f, document_id, company, fiscal_year),
        report=report,
        progress_base=0.5,
    )

    mark_primary(fte_rows)

    async with session_scope() as session:
        await session.execute(delete(FteRow).where(FteRow.document_id == document_id))
        await session.execute(delete(TargetRow).where(TargetRow.document_id == document_id))
        session.add_all(_unique_by_id(fte_rows))
        session.add_all(_unique_by_id(target_rows))

        document = (
            await session.execute(select(DocumentRow).where(DocumentRow.id == document_id))
        ).scalar_one()
        document.extraction_version = version
        document.extraction_rejected = result.rejected_total

    result.fte = len(fte_rows)
    result.targets = len(target_rows)
    result.seconds = asyncio.get_event_loop().time() - started
    logger.info(
        "Extracted %s: %d FTE, %d targets, %d rejected (%s) in %.0fs",
        document_id,
        result.fte,
        result.targets,
        result.rejected_total,
        result.rejected or "none",
        result.seconds,
    )
    return result


async def _run_kind(
    llm,
    candidates: list[Candidate],
    *,
    kind: str,
    system: str,
    schema,
    value_field: str | None,
    result: ExtractionResult,
    build,
    report,
    progress_base: float,
    optional_value_fields: tuple[str, ...] = (),
) -> list:
    """Run one extraction kind over its candidates."""
    settings = get_settings()
    semaphore = asyncio.Semaphore(max(1, settings.extract_concurrency))
    rows: list = []
    done = 0

    async def one(candidate: Candidate):
        """Extract from one passage, isolating its failures."""
        async with semaphore:
            try:
                return candidate, await extract_from_chunk(
                    llm,
                    chunk=candidate.chunk,
                    system=system,
                    schema=schema,
                    value_field=value_field,
                    optional_value_fields=optional_value_fields,
                )
            except Exception as exc:
                logger.warning(
                    "Extraction failed on chunk %s (%s: %s); skipping",
                    candidate.chunk.id,
                    exc.__class__.__name__,
                    exc,
                )
                return candidate, None

    for coro in asyncio.as_completed([one(c) for c in candidates]):
        candidate, outcome = await coro
        if outcome is None:
            result.rejected["passage_failed"] = result.rejected.get("passage_failed", 0) + 1
        else:
            for reason, count in outcome.rejected.items():
                result.rejected[reason] = result.rejected.get(reason, 0) + count
            for finding in outcome.findings:
                rows.append(build(candidate, finding))
        done += 1
        await report(
            f"{kind}: {done}/{len(candidates)} passages, {len(rows)} found",
            progress_base + 0.5 * done / max(len(candidates), 1),
        )

    return rows

# --------------------------------------------------------------------------
# Row construction
# --------------------------------------------------------------------------
def _confidence_for(candidate: Candidate) -> str:
    if candidate.reason == "lexical+vector":
        return "high"
    if candidate.reason == "lexical":
        return "medium"
    return "low"

def _clip(value: str | None, limit: int) -> str | None:
    if value is None:
        return None
    return value[:limit]


def _numeric(value: str | None) -> float | None:
    if not value:
        return None
    cleaned = value.strip().replace(",", "").replace("%", "").replace("+", "")
    negative = cleaned.startswith("(") and cleaned.endswith(")")
    cleaned = cleaned.strip("()").replace("−", "-")
    try:
        number = float(cleaned)
    except ValueError:
        return None
    return -number if negative else number


def _build_fte_row(candidate: Candidate, finding: ValidatedFinding, document_id, company, year):
    payload = finding.payload
    chunk = candidate.chunk
    identity = "|".join(
        [
            payload.value_verbatim,
            payload.measure,
            payload.population_label or "",
            payload.basis,
            payload.scope,
            payload.segment_label or "",
            payload.employment_type,
        ]
    ).lower()
    return FteRow(
        id=_row_id(chunk.id, "fte", identity, finding.quote),
        document_id=document_id,
        chunk_id=chunk.id,
        company=company,
        fiscal_year=year,
        page=finding.page,
        bbox=chunk.bbox,
        quote=finding.quote,
        heading_path=chunk.heading_path or [],
        confidence=_confidence_for(candidate),
        verified=True,
        value_verbatim=_clip(payload.value_verbatim, 128),
        value_numeric=_numeric(payload.value_verbatim),
        measure=payload.measure,
        population_label=_clip(payload.population_label, 256),
        basis=payload.basis,
        scope=payload.scope,
        segment_label=_clip(payload.segment_label, 256),
        employment_type=payload.employment_type,
        period_label=_clip(payload.period_label, 64),
        is_primary=False,
    )


def _build_target_row(candidate: Candidate, finding: ValidatedFinding, document_id, company, year):
    payload = finding.payload
    chunk = candidate.chunk
    identity = "|".join(
        [
            payload.metric,
            str(payload.target_year or ""),
            payload.target_value_verbatim or "",
            payload.metric_category,
        ]
    ).lower()
    return TargetRow(
        id=_row_id(chunk.id, "target", identity, finding.quote),
        document_id=document_id,
        chunk_id=chunk.id,
        company=company,
        fiscal_year=year,
        page=finding.page,
        bbox=chunk.bbox,
        quote=finding.quote,
        heading_path=chunk.heading_path or [],
        confidence=_confidence_for(candidate),
        verified=True,
        metric=_clip(payload.metric, 512),
        metric_category=payload.metric_category,
        target_value_verbatim=_clip(payload.target_value_verbatim, 128),
        target_value_numeric=_numeric(payload.target_value_verbatim),
        unit=_clip(payload.unit, 64),
        direction=payload.direction,
        baseline_year=payload.baseline_year,
        baseline_value_verbatim=_clip(payload.baseline_value_verbatim, 128),
        target_year=payload.target_year,
        scope_boundary=_clip(payload.scope_boundary, 512),
        status_verbatim=_clip(payload.status_verbatim, 512),
    )


# --------------------------------------------------------------------------
# Primary selection
# --------------------------------------------------------------------------
def mark_primary(rows: list) -> None:
    """Flag one FTE row as the headline figure, under a stated rule."""
    for row in rows:
        row.is_primary = False

    eligible = [
        r
        for r in rows
        if r.measure == "headcount" and r.scope == "group" and not _contradicts_group(r)
    ]
    if not eligible:
        return

    def rank(row) -> tuple:
        return (
            {"internal": 0, "total": 1, "unknown": 2, "external": 3}.get(row.employment_type, 3),
            -(row.value_numeric or 0.0),
            0 if row.basis == "year_end" else 1 if row.basis == "unknown" else 2,
            {"high": 0, "medium": 1, "low": 2}.get(row.confidence, 3),
        )

    rows_sorted = sorted(eligible, key=rank)
    best = rows_sorted[0]
    if best.basis == "average" and any(r.basis != "average" for r in eligible):
        best = next(r for r in rows_sorted if r.basis != "average")
    best.is_primary = True

_SEGMENT_HEADINGS = ("group functions", "wealth management", "corporate banking", "personal &")

def _contradicts_group(row) -> bool:
    """Whether the row's own evidence disagrees with `scope == "group"`. These two checks are deterministic and beat the label when they disagree with it."""
    if row.segment_label:
        # A named segment and "the whole group" cannot both be true.
        return True

    heading = " › ".join(row.heading_path or []).lower()
    return any(name in heading for name in _SEGMENT_HEADINGS)
