"""Batching vectors into requests Qdrant will accept."""
from __future__ import annotations

from qdrant_client import models

from app.ingest.vectorstore import _estimated_json_bytes, batch_points

#: What the server actually enforces.
QDRANT_LIMIT = 33_554_432

#: nomic-embed-text-v1.5 dimensions
DIMS = 768

def _point(index: int, text_chars: int = 500) -> models.PointStruct:
    return models.PointStruct(
        id=f"0000000-0000-0000-0000-{index:012d}",
        vector=[0.05436271056532860] * DIMS,
        payload={
            "document_id": "doc_abc123",
            "chunk_id": f"chunk-{index}",
            "company": "ABN AMRO Bank",
            "fiscal_year": 2025,
            "page_start": index,
            "page_end": index,
            "kind": "text",
            "heading_path": ["Our People"],
            "text": "x" * text_chars,
        },
    )

def test_a_single_batch_is_returned_when_everything_fits():
    batches = batch_points([_point(i) for i in range(10)], max_bytes=10_000_000, max_count=512)
    assert len(batches) == 1

def test_no_point_is_lost_when_splitting():
    """A dropped chunk is unretrievable and uncitable"""
    points = [_point(i) for i in range(1000)]
    batches = batch_points(points, max_bytes=1_000_000, max_count=512)

    flattened = [p for batch in batches for p in batch]
    assert len(flattened) == 1000
    assert [p.id for p in flattened] == [p.id for p in points]


def test_every_batch_fits_under_the_byte_budget():
    points = [_point(i) for i in range(500)]
    budget = 2_000_000
    for batch in batch_points(points, max_bytes=budget, max_count=512):
        assert sum(_estimated_json_bytes(p) for p in batch) <= budget or len(batch) == 1


def test_an_oversized_point_is_emitted_alone_rather_than_dropped():
    huge = _point(0, text_chars=4000)
    batches = batch_points([huge], max_bytes=1, max_count=512)
    assert len(batches) == 1
    assert batches[0][0].id == huge.id


def test_the_vector_dominates_a_point_not_its_text():
    small = _estimated_json_bytes(_point(0, text_chars=100))
    large = _estimated_json_bytes(_point(0, text_chars=4000))

    assert small > 12_000, "the vector alone should dominate"
    assert large < small * 1.5, "text is a minor contributor"


def test_a_full_length_filing_would_not_have_fitted_in_one_request():
    filing = [_point(i, text_chars=4000 if i % 3 == 0 else 800) for i in range(2000)]
    total = sum(_estimated_json_bytes(p) for p in filing)
    assert total > QDRANT_LIMIT, f"expected to exceed the limit, got {total}"

    batches = batch_points(filing, max_bytes=16 * 1024 * 1024, max_count=512)
    assert len(batches) > 1
    for batch in batches:
        assert sum(_estimated_json_bytes(p) for p in batch) < QDRANT_LIMIT
