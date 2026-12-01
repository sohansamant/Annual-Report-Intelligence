"""Qdrant access.

Server mode under compose, embedded on-disk mode without it — the same code
either way, decided by whether `QDRANT_URL` is set.

Payload carries `company` and `fiscal_year` so retrieval can be scoped to a
specific report, which is what makes "compare FY2024 to FY2025" answerable.
"""
from __future__ import annotations
import json
import logging
from functools import lru_cache
from typing import Any

from qdrant_client import AsyncQdrantClient, models

from app.core.config import get_settings

logger = logging.getLogger(__name__)

#: JSON renders a float as roughly 20 characters ("0.05436271056532860").
_BYTES_PER_FLOAT = 20
#: Point id, field names, braces and commas.
_POINT_OVERHEAD_BYTES = 256
#: Used only if a payload somehow will not serialise; deliberately pessimistic so an unmeasurable point makes its batch smaller rather than larger.
_FALLBACK_PAYLOAD_BYTES = 64 * 1024

@lru_cache(maxsize=1)
def get_client() -> AsyncQdrantClient:
    settings = get_settings()
    if settings.qdrant_url:
        logger.info("Qdrant: server at %s", settings.qdrant_url)
        return AsyncQdrantClient(url=settings.qdrant_url, prefer_grpc=False)

    settings.qdrant_path.mkdir(parents=True, exist_ok=True)
    logger.info("Qdrant: embedded at %s", settings.qdrant_path)
    return AsyncQdrantClient(path=str(settings.qdrant_path))

async def ensure_collection(vector_size: int) -> None:
    """Create the collection if absent, and index the fields we filter on.
    """
    client = get_client()
    name = get_settings().qdrant_collection

    if await client.collection_exists(name):
        info = await client.get_collection(name)
        existing = info.config.params.vectors.size
        if existing != vector_size:
            raise RuntimeError(
                f"Collection {name!r} has vector size {existing}, but the configured "
                f"embedding model produces {vector_size}. Change EMBEDDING_MODEL back, "
                f"or drop the collection to re-index."
            )
        return

    logger.info("Creating Qdrant collection %r (size=%d)", name, vector_size)
    await client.create_collection(
        collection_name=name,
        vectors_config=models.VectorParams(size=vector_size, distance=models.Distance.COSINE),
    )
    for field, schema in (
        ("company", models.PayloadSchemaType.KEYWORD),
        ("fiscal_year", models.PayloadSchemaType.INTEGER),
        ("document_id", models.PayloadSchemaType.KEYWORD),
        ("kind", models.PayloadSchemaType.KEYWORD),
    ):
        await client.create_payload_index(
            collection_name=name, field_name=field, field_schema=schema
        )

def _estimated_json_bytes(point: models.PointStruct) -> int:
    """Roughly how large this point will be once serialised.

    Counted rather than assumed, because point sizes vary by an order of
    magnitude: a heading chunk is a few hundred bytes while a wide financial
    table runs to `max_chunk_chars`. Batching on a fixed count would therefore
    still overflow on a table-heavy document — the failure this exists to
    prevent.

    The vector dominates and is predictable: a float serialises to roughly 20
    characters of JSON, so 768 dimensions is ~15 KB before any text.
    """
    try:
        payload_bytes = len(json.dumps(point.payload, default=str))
    except (TypeError, ValueError):
        payload_bytes = _FALLBACK_PAYLOAD_BYTES

    vector = point.vector if isinstance(point.vector, list) else []
    return payload_bytes + len(vector) * _BYTES_PER_FLOAT + _POINT_OVERHEAD_BYTES


def batch_points(
    points: list[models.PointStruct], max_bytes: int, max_count: int
) -> list[list[models.PointStruct]]:
    """Split points into requests that fit inside Qdrant's payload limit.
    """
    batches: list[list[models.PointStruct]] = []
    current: list[models.PointStruct] = []
    current_bytes = 0

    for point in points:
        size = _estimated_json_bytes(point)
        too_big = current_bytes + size > max_bytes
        too_many = len(current) >= max_count
        if current and (too_big or too_many):
            batches.append(current)
            current, current_bytes = [], 0
        current.append(point)
        current_bytes += size

    if current:
        batches.append(current)
    return batches


async def upsert_chunks(points: list[models.PointStruct]) -> None:
    """Write vectors, in requests small enough for the server to accept.

    Qdrant rejects a JSON body above 32 MB.
    """
    if not points:
        return

    settings = get_settings()
    client = get_client()
    name = settings.qdrant_collection

    batches = batch_points(
        points,
        max_bytes=settings.qdrant_upsert_max_bytes,
        max_count=settings.qdrant_upsert_batch_size,
    )
    if len(batches) > 1:
        logger.info("Upserting %d points in %d batches", len(points), len(batches))

    for index, batch in enumerate(batches, start=1):
        await client.upsert(collection_name=name, points=batch, wait=True)
        if len(batches) > 1:
            logger.info("  upserted batch %d/%d (%d points)", index, len(batches), len(batch))

async def delete_document(document_id: str) -> None:
    """Remove every vector for a document.
    """
    client = get_client()
    name = get_settings().qdrant_collection
    if not await client.collection_exists(name):
        return
    await client.delete(
        collection_name=name,
        points_selector=models.FilterSelector(
            filter=models.Filter(
                must=[
                    models.FieldCondition(
                        key="document_id", match=models.MatchValue(value=document_id)
                    )
                ]
            )
        ),
        wait=True,
    )

async def search(
    vector: list[float],
    *,
    limit: int = 20,
    document_id: str | None = None,
    companies: list[str] | None = None,
    fiscal_years: list[int] | None = None,
    kinds: list[str] | None = None,
) -> list[models.ScoredPoint]:
    """Nearest chunks, optionally scoped.

    Scoping is a payload filter rather than a post-filter
    """
    client = get_client()
    name = get_settings().qdrant_collection
    if not await client.collection_exists(name):
        return []

    must: list[models.Condition] = []
    if document_id:
        must.append(
            models.FieldCondition(key="document_id", match=models.MatchValue(value=document_id))
        )
    if companies:
        must.append(models.FieldCondition(key="company", match=models.MatchAny(any=companies)))
    if fiscal_years:
        must.append(
            models.FieldCondition(key="fiscal_year", match=models.MatchAny(any=fiscal_years))
        )
    if kinds:
        must.append(models.FieldCondition(key="kind", match=models.MatchAny(any=kinds)))

    result = await client.query_points(
        collection_name=name,
        query=vector,
        limit=limit,
        query_filter=models.Filter(must=must) if must else None,
        with_payload=True,
    )
    return result.points

async def count_points(document_id: str | None = None) -> int:
    client = get_client()
    name = get_settings().qdrant_collection
    if not await client.collection_exists(name):
        return 0
    flt = None
    if document_id:
        flt = models.Filter(
            must=[
                models.FieldCondition(
                    key="document_id", match=models.MatchValue(value=document_id)
                )
            ]
        )
    result = await client.count(collection_name=name, count_filter=flt, exact=True)
    return result.count

async def health() -> dict[str, Any]:
    settings = get_settings()
    try:
        client = get_client()
        collections = await client.get_collections()
        exists = await client.collection_exists(settings.qdrant_collection)
        return {
            "reachable": True,
            "mode": "server" if settings.qdrant_url else "embedded",
            "collection": settings.qdrant_collection,
            "collection_exists": exists,
            "points": await count_points() if exists else 0,
            "collections": len(collections.collections),
        }
    except Exception as exc: 
        return {
            "reachable": False,
            "mode": "server" if settings.qdrant_url else "embedded",
            "detail": f"{exc.__class__.__name__}: {exc}",
        }

def reset_cache() -> None:
    """Test hook."""
    get_client.cache_clear()
