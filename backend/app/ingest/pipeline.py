"""Ingestion pipeline: parse → chunk → embed → index.

Idempotent by construction:

* a document's identity is the SHA-256 of its bytes;
* chunk IDs are `uuid5(content_hash, pipeline_version, ordinal)`;
* Postgres and Qdrant both **upsert** on those IDs.

Re-running ingestion therefore converges on the same rows instead of duplicating them, and bumping `pipeline_version` produces a fresh ID space so a re-index cleanly replaces the previous one.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from qdrant_client import models as qmodels
from sqlalchemy import delete, select

from app.core.config import get_settings
from app.db import Chunk as ChunkRow
from app.db import Document as DocumentRow
from app.db import session_scope
from app.extract.runner import ExtractionResult, extract_document
from app.ingest import vectorstore
from app.ingest.chunker import chunk_document, chunk_id_for
from app.models import loadEmbeddingModel
from app.parsers import get_parser

logger = logging.getLogger(__name__)

CHUNKER_VERSION = "1"

#: Embedding calls are batched
EMBED_BATCH_SIZE = 32

@dataclass(slots=True)
class IngestResult:
    document_id: str
    company: str
    fiscal_year: int
    pages: int
    chunks: int
    tables: int
    already_ingested: bool
    reindexed: bool
    seconds: float
    fte: int = 0
    targets: int = 0
    rejected: int = 0


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compute_file_sha256(path: Path, chunk_bytes: int = 1024 * 1024) -> str:
    """SHA-256 of a file, read in chunks so memory stays flat for any file size."""
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(chunk_bytes):
            hasher.update(chunk)
    return hasher.hexdigest()


def has_pdf_signature(path: Path) -> bool:
    with path.open("rb") as handle:
        return handle.read(5) == b"%PDF-"


def compute_pipeline_version(parser_version: str) -> str:
    """Fingerprint of everything that affects what ends up in the index."""
    settings = get_settings()
    material = "|".join(
        [
            parser_version,
            f"chunker-{CHUNKER_VERSION}",
            f"target-{settings.chunk_target_chars}",
            f"overlap-{settings.chunk_overlap_chars}",
            f"ceiling-{settings.max_chunk_chars}",
            f"embed-{settings.effective_embedding_provider}-{settings.embedding_model}",
            f"prefix-{settings.embedding_document_prefix}",
        ]
    )
    return hashlib.sha256(material.encode()).hexdigest()[:16]

# --------------------------------------------------------------------------
# Metadata inference
# --------------------------------------------------------------------------

#: A four-digit year anywhere in the filename.
#:
#: Deliberately not `\b(19|20)\d{2}\b`: `_` counts as a word character, so that
#: pattern never matches "Annual_Report_2025" and the year silently fell back to
#: today's. A 2025 filing then indexed as FY2026, which makes "scope this to
#: FY2025" impossible to satisfy. Bounded by non-digits instead of word
#: boundaries so separators of any kind work.
_YEAR_RE = re.compile(r"(?<!\d)(19|20)\d{2}(?!\d)")

#: Filename noise that is never part of a company's name.
_NOISE_WORDS = frozenset(
    {
        "annual",
        "report",
        "reports",
        "accounts",
        "and",
        "the",
        "group",
        "plc",
        "nv",
        "n",
        "v",
        "ag",
        "sa",
        "final",
        "full",
        "year",
        "fy",
        "ar",
        "pdf",
        "en",
        "english",
    }
)

def infer_company(filename: str) -> str:
    """Best-effort company name from the filename.

    Filenames are the only metadata an uploaded PDF carries, and they are
    inconsistent — "unilever-annual-report-and-accounts-2024" and
    "ABN_AMRO_Bank_-_Annual_Report_2025-1-60" need the same treatment.
    """
    stem = Path(filename).stem
    words = [w for w in re.split(r"[\s\-_.]+", stem) if w]

    kept: list[str] = []
    for word in words:
        lowered = word.lower()
        if word.isdigit():
            continue
        if lowered in _NOISE_WORDS:
            continue
        kept.append(word)

    if not kept:
        return "Unknown"

    return " ".join(w if w.isupper() else w.title() for w in kept)

def infer_fiscal_year(filename: str) -> int:
    """Reporting year from the filename, falling back to the current year."""
    matches = [int(m.group()) for m in _YEAR_RE.finditer(Path(filename).stem)]
    if matches:
        return max(matches)
    return datetime.now(UTC).year

# --------------------------------------------------------------------------
# Pipeline
# --------------------------------------------------------------------------

async def ingest_pdf(
    pdf_path: Path,
    *,
    company: str | None = None,
    fiscal_year: int | None = None,
    force: bool = False,
    page_range: tuple[int, int] | None = None,
    progress=None,
) -> IngestResult:
    """Ingest one PDF. Safe to call repeatedly with the same file."""
    started = asyncio.get_event_loop().time()

    if not await asyncio.to_thread(has_pdf_signature, pdf_path):
        raise ValueError(f"{pdf_path.name} does not look like a PDF")

    content_hash = await asyncio.to_thread(compute_file_sha256, pdf_path)
    company = company or infer_company(pdf_path.name)
    fiscal_year = fiscal_year or infer_fiscal_year(pdf_path.name)

    parser = get_parser()
    pipeline_version = compute_pipeline_version(parser.version())

    async def report(stage: str, pct: float, detail: str = "") -> None:
        logger.info("[%s] %s %.0f%% %s", pdf_path.name, stage, pct * 100, detail)
        if progress:
            await progress(stage, pct, detail)

    # --- 1. Idempotency check ------------------------------------------
    async with session_scope() as session:
        existing = (
            await session.execute(
                select(DocumentRow).where(DocumentRow.content_sha256 == content_hash)
            )
        ).scalar_one_or_none()

        if existing and not force:
            if (
                existing.status == "ready"
                and existing.pipeline_version == pipeline_version
            ):
                logger.info("%s already ingested — no work to do", pdf_path.name)
                return IngestResult(
                    document_id=existing.id,
                    company=existing.company,
                    fiscal_year=existing.fiscal_year,
                    pages=existing.page_count,
                    chunks=existing.chunk_count,
                    tables=existing.table_count,
                    already_ingested=True,
                    reindexed=False,
                    seconds=0.0,
                )
            # Same bytes but a stale pipeline — re-index rather than skip.
            logger.info(
                "%s known but pipeline changed (%s -> %s); re-indexing",
                pdf_path.name,
                existing.pipeline_version or "none",
                pipeline_version,
            )

        document_id = existing.id if existing else f"doc_{uuid.uuid4().hex[:12]}"
        reindexing = existing is not None

        if existing:
            document = existing
        else:
            document = DocumentRow(id=document_id, content_sha256=content_hash)
            session.add(document)

        document.filename = pdf_path.name
        document.company = company
        document.fiscal_year = fiscal_year
        document.source_path = str(pdf_path.resolve())
        document.size_bytes = pdf_path.stat().st_size
        document.status = "parsing"
        document.progress = 0.05
        document.error = None
        document.pipeline_version = pipeline_version
        document.parser_used = parser.name

    try:
        # --- 2. Parse ---------------------------------------------------
        await report("parsing", 0.05, f"{parser.name} on {pdf_path.name}")
        # Docling is synchronous and CPU/GPU bound; off-thread so it does not
        # block the event loop serving the API.
        parsed = await asyncio.to_thread(parser.parse, pdf_path, page_range)

        await report("parsing", 0.35, f"{parsed.page_count} pages, {parsed.table_count} tables")

        # --- 3. Chunk ---------------------------------------------------
        await _set_stage(document_id, "chunking", 0.4)
        chunks = chunk_document(parsed)
        if not chunks:
            raise ValueError(
                f"{pdf_path.name} produced no chunks — the PDF may be image-only. "
                "Set DOCLING_DO_OCR=true to parse scanned pages."
            )
        await report("chunking", 0.45, f"{len(chunks)} chunks")

        # --- 4. Embed ---------------------------------------------------
        await _set_stage(document_id, "embedding", 0.5)
        embedder = loadEmbeddingModel()

        vectors: list[list[float]] = []
        for start in range(0, len(chunks), EMBED_BATCH_SIZE):
            batch = chunks[start : start + EMBED_BATCH_SIZE]
            vectors.extend(await embedder.aembed_documents([c.embed_text for c in batch]))

            done = min(start + EMBED_BATCH_SIZE, len(chunks))
            await report("embedding", 0.5 + 0.35 * done / len(chunks), f"{done}/{len(chunks)}")

        if len(vectors) != len(chunks):
            raise RuntimeError(f"Embedded {len(vectors)} vectors for {len(chunks)} chunks")

        # --- 5. Index ---------------------------------------------------
        await _set_stage(document_id, "embedding", 0.85)
        await vectorstore.ensure_collection(len(vectors[0]))
        # Clear first: a re-parse that yields fewer chunks would otherwise
        # leave the previous run's chunks behind as orphan records.
        if reindexing:
            await vectorstore.delete_document(document_id)

        points: list[qmodels.PointStruct] = []
        rows: list[ChunkRow] = []
        for chunk, vector in zip(chunks, vectors, strict=True):

            cid = chunk_id_for(content_hash, pipeline_version, chunk.ordinal)

            points.append(
                qmodels.PointStruct(
                    id=cid,
                    vector=vector,
                    payload={
                        "document_id": document_id,
                        "chunk_id": cid,
                        "company": company,
                        "fiscal_year": fiscal_year,
                        "page_start": chunk.page_start,
                        "page_end": chunk.page_end,
                        "kind": chunk.kind,
                        "heading_path": chunk.heading_path,
                        "text": chunk.text,
                    },
                )
            )
            rows.append(
                ChunkRow(
                    id=cid,
                    document_id=document_id,
                    ordinal=chunk.ordinal,
                    kind=chunk.kind,
                    text=chunk.text,
                    embed_text=chunk.embed_text,
                    page_start=chunk.page_start,
                    page_end=chunk.page_end,
                    bbox=chunk.bbox,
                    heading_path=chunk.heading_path,
                    page_map=chunk.page_map,
                    company=company,
                    fiscal_year=fiscal_year,
                    table_rows=chunk.table_rows,
                    table_cols=chunk.table_cols,
                    char_count=chunk.char_count,
                    indexed=True,
                )
            )

        await vectorstore.upsert_chunks(points)
        logger.info(f'Total Points inserted into QdrantDB: {len(points)}')

        async with session_scope() as session:
            # Replace wholesale: chunk IDs are deterministic, but a re-parse
            # can produce a different count, so stale rows must be deleted.
            await session.execute(delete(ChunkRow).where(ChunkRow.document_id == document_id))
            session.add_all(rows)

            document = (
                await session.execute(select(DocumentRow).where(DocumentRow.id == document_id))
            ).scalar_one()
            document.page_count = parsed.page_count
            document.chunk_count = len(chunks)
            document.table_count = parsed.table_count
            document.parse_seconds = parsed.duration_seconds
            document.stage_detail = ""

        # --- 6. Extract -------------------------------------------------
        # Last, and deliberately non-fatal: the index is already durable at this point, so a model that is slow, unreachable or newly reconfigured must not undo a parse that cost minutes.

        logging.info('Beginning extraction of FTE and sustainability')
        extraction: ExtractionResult | None = None
        if get_settings().extract_on_ingest:
            await _set_stage(document_id, "extracting", 0.9)
            try:
                extraction = await extract_document(
                    document_id,
                    force=reindexing or force,
                    progress=lambda stage, pct, detail: report(stage, 0.9 + 0.1 * pct, detail),
                )
            except Exception as exc:
                logger.exception(
                    "Extraction failed for %s; document stays searchable", pdf_path.name
                )
                async with session_scope() as session:
                    document = (
                        await session.execute(
                            select(DocumentRow).where(DocumentRow.id == document_id)
                        )
                    ).scalar_one()
                    document.error = f"Extraction failed: {exc.__class__.__name__}: {exc}"[:2000]

        async with session_scope() as session:
            document = (
                await session.execute(select(DocumentRow).where(DocumentRow.id == document_id))
            ).scalar_one()
            document.status = "ready"
            document.progress = 1.0
            document.ingested_at = datetime.now(UTC)

        elapsed = asyncio.get_event_loop().time() - started
        await report("ready", 1.0, f"{len(chunks)} chunks in {elapsed:.0f}s")

        return IngestResult(
            document_id=document_id,
            company=company,
            fiscal_year=fiscal_year,
            pages=parsed.page_count,
            chunks=len(chunks),
            tables=parsed.table_count,
            already_ingested=False,
            reindexed=reindexing,
            seconds=elapsed,
            fte= extraction.fte if extraction else 0,
            targets= extraction.targets if extraction else 0,
            rejected= extraction.rejected_total if extraction else 0,
        )

    except Exception as exc:
        logger.exception("Ingestion failed for %s", pdf_path.name)
        async with session_scope() as session:
            document = (
                await session.execute(select(DocumentRow).where(DocumentRow.id == document_id))
            ).scalar_one_or_none()
            if document:
                document.status = "failed"
                document.error = f"{exc.__class__.__name__}: {exc}"[:2000]
        raise


async def _set_stage(document_id: str, stage: str, progress: float, detail: str = "") -> None:
    async with session_scope() as session:
        document = (
            await session.execute(select(DocumentRow).where(DocumentRow.id == document_id))
        ).scalar_one_or_none()
        if document:
            document.status = stage
            document.progress = progress
            document.stage_detail = detail
