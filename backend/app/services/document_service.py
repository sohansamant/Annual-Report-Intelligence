"""Document upload and background ingestion.

An upload is **streamed** to disk in fixed-size chunks: the file is never held
in memory as a whole, its SHA-256 is computed incrementally as the bytes pass
through, and the size limit is enforced as soon as it is crossed rather than
after the full body has been read.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import uuid
from dataclasses import dataclass
from pathlib import Path

from fastapi import BackgroundTasks, UploadFile
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.core.exceptions import (
    BadRequestError,
    NotFoundError,
    PayloadTooLargeError,
    UnsupportedMediaTypeError,
)
from app.ingest.pipeline import infer_company, infer_fiscal_year, ingest_pdf
from app.repositories import document_repository
from app.schemas import Document, IngestionStatus, UploadResponse

logger = logging.getLogger(__name__)

PDF_MAGIC = b"%PDF-"

# One ingestion at a time — parsing is CPU/GPU heavy and the model servers are
# sized for a single document in flight.
_ingest_lock = asyncio.Lock()


# --------------------------------------------------------------------------
# Queries
# --------------------------------------------------------------------------
async def list_documents(
    *, company: str | None, fiscal_year: int | None, limit: int, offset: int
) -> list[Document]:
    return await document_repository.list_documents(
        company=company, fiscal_year=fiscal_year, limit=limit, offset=offset
    )


async def get_document(document_id: str) -> Document:
    document = await document_repository.get_document(document_id)
    if document is None:
        raise NotFoundError(f"No document with id {document_id!r}")
    return document


async def get_ingestion_status(document_id: str) -> IngestionStatus:
    status = await document_repository.get_ingestion_status(document_id)
    if status is None:
        raise NotFoundError(f"No document with id {document_id!r}")
    return status


# --------------------------------------------------------------------------
# Streaming upload
# --------------------------------------------------------------------------
@dataclass(slots=True)
class StoredUpload:
    path: Path
    sha256: str
    size: int


async def stream_upload_to_disk(
    file: UploadFile,
    directory: Path,
    *,
    max_bytes: int,
    chunk_bytes: int,
) -> StoredUpload:
    """Copy an upload to a temporary file in `directory`, chunk by chunk.

    Memory use is bounded by `chunk_bytes` regardless of the file's size. The
    first chunk is checked for the PDF signature, so a non-PDF is rejected
    after one read instead of after the whole body. On any failure the partial
    file is removed.
    """
    directory.mkdir(parents=True, exist_ok=True)
    temp_path = directory / f".upload-{uuid.uuid4().hex}.part"
    hasher = hashlib.sha256()
    size = 0

    try:
        with temp_path.open("wb") as out:
            while chunk := await file.read(chunk_bytes):
                if size == 0 and not chunk.startswith(PDF_MAGIC):
                    raise UnsupportedMediaTypeError("File does not look like a PDF")

                size += len(chunk)
                if size > max_bytes:
                    raise PayloadTooLargeError(
                        f"File exceeds the {max_bytes // (1024 * 1024)} MB limit"
                    )

                hasher.update(chunk)
                await run_in_threadpool(out.write, chunk)

        if size == 0:
            raise BadRequestError("Uploaded file is empty")

    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise

    return StoredUpload(path=temp_path, sha256=hasher.hexdigest(), size=size)


async def upload_document(
    file: UploadFile,
    background: BackgroundTasks,
    *,
    company: str | None,
    fiscal_year: int | None,
    force: bool,
) -> UploadResponse:
    if not (file.filename or "").lower().endswith(".pdf"):
        raise UnsupportedMediaTypeError("Only PDF uploads are supported")

    settings = get_settings()
    filename = Path(file.filename or "uploadedPDF.pdf").name
    logger.info("Receiving upload: %s", filename)

    stored = await stream_upload_to_disk(
        file,
        settings.reports_dir,
        max_bytes=settings.max_upload_bytes,
        chunk_bytes=settings.upload_chunk_bytes,
    )

    try:
        existing = await document_repository.get_by_sha256(stored.sha256)
        if existing is not None and existing.status == "ready" and not force:
            stored.path.unlink(missing_ok=True)
            return UploadResponse(document=existing, job_id=None, already_ingested=True)

        # Atomic on the same filesystem: readers never see a half-written PDF.
        destination = settings.reports_dir / filename
        os.replace(stored.path, destination)
    except BaseException:
        stored.path.unlink(missing_ok=True)
        raise

    resolved_company = company or infer_company(filename)
    resolved_year = fiscal_year or infer_fiscal_year(filename)
    logger.info("Stored %s (%d bytes, sha256=%s)", filename, stored.size, stored.sha256[:12])

    background.add_task(run_ingestion, destination, resolved_company, resolved_year, force)

    placeholder = Document(
        id=existing.id if existing else f"pending_{stored.sha256[:12]}",
        content_sha256=stored.sha256,
        filename=filename,
        company=resolved_company,
        fiscal_year=resolved_year,
        page_count=existing.page_count if existing else 0,
        status="queued",
        parser_used=settings.parser_provider,
        pipeline_version="",
        chunk_count=0,
        ingested_at=None,
        error=None,
    )
    return UploadResponse(
        document=placeholder, job_id=stored.sha256[:12], already_ingested=False
    )


async def run_ingestion(path: Path, company: str, fiscal_year: int, force: bool) -> None:
    """Background task: ingest one stored PDF, serialised by `_ingest_lock`."""
    async with _ingest_lock:
        try:
            result = await ingest_pdf(path, company=company, fiscal_year=fiscal_year, force=force)
            logger.info(
                "Ingested %s: %d chunks, %d tables in %.0fs",
                path.name,
                result.chunks,
                result.tables,
                result.seconds,
            )
        except Exception:
            logger.exception("Background ingestion failed for %s", path.name)
