"""Streaming uploads and the request-size guard."""
from __future__ import annotations

import hashlib
import io
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI, UploadFile

from app.core.config import get_settings
from app.core.exceptions import (
    BadRequestError,
    PayloadTooLargeError,
    UnsupportedMediaTypeError,
)
from app.core.middleware import MaxBodySizeMiddleware
from app.services import document_service
from app.services.document_service import stream_upload_to_disk

PDF = b"%PDF-1.7\n" + b"x" * 10_000


def _upload(payload: bytes, name: str = "Acme_Annual_Report_2024.pdf") -> UploadFile:
    return UploadFile(file=io.BytesIO(payload), filename=name)


def _leftovers(directory: Path) -> list[Path]:
    return list(directory.glob(".upload-*.part"))


# --------------------------------------------------------------------------
# stream_upload_to_disk
# --------------------------------------------------------------------------
async def test_streams_in_chunks_and_hashes_incrementally(tmp_path: Path):
    stored = await stream_upload_to_disk(
        _upload(PDF), tmp_path, max_bytes=1_000_000, chunk_bytes=1024
    )
    assert stored.size == len(PDF)
    assert stored.sha256 == hashlib.sha256(PDF).hexdigest()
    assert stored.path.read_bytes() == PDF


async def test_oversized_file_is_rejected_and_partial_file_removed(tmp_path: Path):
    with pytest.raises(PayloadTooLargeError):
        await stream_upload_to_disk(_upload(PDF), tmp_path, max_bytes=4096, chunk_bytes=1024)
    assert _leftovers(tmp_path) == []


async def test_non_pdf_is_rejected_after_the_first_chunk(tmp_path: Path):
    with pytest.raises(UnsupportedMediaTypeError):
        await stream_upload_to_disk(
            _upload(b"GIF89a" + b"x" * 5000), tmp_path, max_bytes=1_000_000, chunk_bytes=1024
        )
    assert _leftovers(tmp_path) == []


async def test_empty_file_is_rejected(tmp_path: Path):
    with pytest.raises(BadRequestError):
        await stream_upload_to_disk(_upload(b""), tmp_path, max_bytes=1024, chunk_bytes=1024)
    assert _leftovers(tmp_path) == []


# --------------------------------------------------------------------------
# HTTP: the real app
# --------------------------------------------------------------------------
@pytest.fixture
def queued(monkeypatch: pytest.MonkeyPatch) -> list[tuple]:
    """Capture background ingestion instead of parsing a PDF."""
    calls: list[tuple] = []

    async def fake_ingestion(*args) -> None:
        calls.append(args)

    monkeypatch.setattr(document_service, "run_ingestion", fake_ingestion)
    return calls


def _client() -> httpx.AsyncClient:
    from app.main import create_app

    return httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()), base_url="http://t")


async def test_upload_endpoint_stores_file_and_queues_ingestion(queued: list[tuple]):
    async with _client() as client:
        response = await client.post(
            "/api/documents",
            files={"file": ("Acme_Annual_Report_2024.pdf", PDF, "application/pdf")},
        )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["already_ingested"] is False
    assert body["document"]["content_sha256"] == hashlib.sha256(PDF).hexdigest()
    assert body["document"]["fiscal_year"] == 2024

    destination = get_settings().reports_dir / "Acme_Annual_Report_2024.pdf"
    assert destination.read_bytes() == PDF
    assert _leftovers(get_settings().reports_dir) == []
    assert len(queued) == 1 and queued[0][0] == destination


async def test_upload_endpoint_maps_domain_errors_to_http(queued: list[tuple]):
    async with _client() as client:
        wrong_ext = await client.post("/api/documents", files={"file": ("a.txt", PDF)})
        not_pdf = await client.post("/api/documents", files={"file": ("a.pdf", b"hello")})
        missing = await client.get("/api/documents/doc_missing")

    assert wrong_ext.status_code == 415
    assert not_pdf.status_code == 415
    assert missing.status_code == 404
    assert queued == []


# --------------------------------------------------------------------------
# MaxBodySizeMiddleware
# --------------------------------------------------------------------------
def _guarded_app(limit: int) -> tuple[FastAPI, list[int]]:
    seen: list[int] = []
    app = FastAPI()

    @app.post("/echo")
    async def echo(file: UploadFile) -> dict:
        data = await file.read()
        seen.append(len(data))
        return {"size": len(data)}

    app.add_middleware(MaxBodySizeMiddleware, max_bytes=limit)
    return app, seen


async def test_declared_content_length_over_limit_is_refused_before_the_handler():
    app, seen = _guarded_app(limit=2048)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    ) as client:
        response = await client.post("/echo", files={"file": ("a.pdf", b"x" * 10_000)})

    assert response.status_code == 413
    assert seen == []


async def test_streamed_body_without_length_is_cut_off_at_the_limit():
    app, seen = _guarded_app(limit=2048)

    async def body():
        # A well-formed multipart head, then file bytes that never end — the
        # shape of a huge upload sent with chunked transfer encoding.
        yield (
            b"--zzz\r\n"
            b'Content-Disposition: form-data; name="file"; filename="a.pdf"\r\n'
            b"Content-Type: application/pdf\r\n\r\n"
        )
        for _ in range(100):
            yield b"x" * 1024

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    ) as client:
        response = await client.post(
            "/echo",
            content=body(),
            headers={"content-type": "multipart/form-data; boundary=zzz"},
        )

    assert response.status_code == 413
    assert seen == []


async def test_body_under_limit_passes_through():
    app, seen = _guarded_app(limit=1_000_000)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    ) as client:
        response = await client.post("/echo", files={"file": ("a.pdf", b"x" * 10_000)})

    assert response.status_code == 200
    assert seen == [10_000]
