"""
plan scope → embed query → filtered vector search → rerank → top passages
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from sqlalchemy import select

from app import observability
from app.core.config import get_settings
from app.db import Chunk as ChunkRow
from app.db import session_scope
from app.ingest import vectorstore
from app.models import loadEmbeddingModel
from app.rag import reranker
from app.rag.planner import QueryPlan
from app.schemas import SourceRef

logger = logging.getLogger(__name__)

@dataclass(slots=True)
class Passage:
    chunk_id: str
    document_id: str
    company: str
    fiscal_year: int
    page_start: int
    page_end: int
    kind: str
    heading_path: list[str]
    text: str
    score: float
    bbox: list[float] | None = None
    reranked: bool = False
    #: What the cross-encoder gave this passage, when it ran. Kept separate from
    #: `score` because they are not the same number on the same scale, and a
    #: trace that showed the dense score next to a reranked order would be
    #: reporting the ranking that was replaced.
    rerank_score: float | None = None

    @property
    def rerank_text(self) -> str:
        if not self.heading_path:
            return self.text
        return f"{' › '.join(self.heading_path)}\n{self.text}"

    @property
    def location(self) -> str:
        """Human-readable citation label, e.g. 'ABN AMRO Bank FY2025, p. 42'."""
        pages = (
            f"p. {self.page_start}"
            if self.page_start == self.page_end
            else f"pp. {self.page_start}–{self.page_end}"
        )
        return f"{self.company} FY{self.fiscal_year}, {pages}"

    def as_source_ref(self) -> SourceRef:
        return SourceRef(
            chunk_id=self.chunk_id,
            document_id=self.document_id,
            company=self.company,
            fiscal_year=self.fiscal_year,
            page=self.page_start,
            bbox=self.bbox,
            # The passage itself is the quote. The verbatim guarantee for chat
            # is that the cited text is exactly what the report says — this is
            # the parsed chunk, not anything the model produced.
            quote=self.text,
        )


@dataclass(slots=True)
class Retrieval:
    passages: list[Passage]
    plan: QueryPlan
    candidates_considered: int = 0
    reranked: bool = False
    rerank_error: str | None = None

    @property
    def is_empty(self) -> bool:
        return not self.passages


#: Characters of a passage shown in a trace. The full text is up to
#: max_chunk_chars, and twenty of those makes a trace slow to load and hard to
#: read — enough to recognise the passage is the job here, not to re-read it.
TRACE_SNIPPET_CHARS = 220

def _traced(passage: Passage, rank: int) -> dict:
    """A passage as it appears in a trace: identity, scores, and a snippet."""
    return {
        "rank": rank,
        "chunk_id": passage.chunk_id,
        "location": passage.location,
        "kind": passage.kind,
        "section": " › ".join(passage.heading_path) or "—",
        "dense_score": round(passage.score, 4),
        "rerank_score": (
            round(passage.rerank_score, 4) if passage.rerank_score is not None else None
        ),
        "snippet": passage.text[:TRACE_SNIPPET_CHARS],
    }


async def retrieve(question: str, plan: QueryPlan) -> Retrieval:
    """Passages for one question, already narrowed and ordered."""
    with observability.span(
        "retrieve",
        input=question,
        scope_companies=plan.companies,
        scope_years=plan.fiscal_years,
        scope_source=plan.source,
    ) as trace:
        retrieval = await _retrieve(question, plan)
        trace.update(
            output=[_traced(p, rank) for rank, p in enumerate(retrieval.passages, start=1)],
            retrieved=len(retrieval.passages),
            candidates=retrieval.candidates_considered,
            reranked=retrieval.reranked,
            rerank_error=retrieval.rerank_error,
        )
        return retrieval


async def _retrieve(question: str, plan: QueryPlan) -> Retrieval:
    settings = get_settings()

    # Its own span because the two halves fail differently and both are silent:
    # an embedding model that answers with the wrong number of dimensions, and
    # a scope filter that excludes everything, both look like "no results".
    with observability.span(
        "vector_search",
        input={
            "question": question,
            "companies": plan.companies,
            "fiscal_years": plan.fiscal_years,
            "limit": settings.retrieval_candidates,
        },
    ) as search_span:
        embedder = loadEmbeddingModel()
        vector = await embedder.aembed_query(question)

        points = await vectorstore.search(
            vector,
            limit=settings.retrieval_candidates,
            companies=plan.companies or None,
            fiscal_years=plan.fiscal_years or None,
        )
        search_span.update(
            output=[
                {"chunk_id": str(point.id), "score": round(float(point.score), 4)}
                for point in points
            ],
            hits=len(points),
            embedding_dims=len(vector),
        )

    if not points:
        return Retrieval(passages=[], plan=plan, candidates_considered=0)

    passages = await _hydrate(points)
    retrieval = Retrieval(passages=passages, plan=plan, candidates_considered=len(passages))

    if settings.rerank_enabled and len(passages) > 1:
        passages = await _rerank(question, passages, retrieval)

    retrieval.passages = passages[: settings.retrieval_top_k]
    logger.info(
        "Retrieved %d/%d passages for %r (scope=%s, reranked=%s)",
        len(retrieval.passages),
        retrieval.candidates_considered,
        question[:200],
        plan.source,
        retrieval.reranked,
    )
    return retrieval


async def _rerank(question: str, passages: list[Passage], retrieval: Retrieval) -> list[Passage]:
    """Re-order passages with the cross-encoder, recording what it changed."""
    settings = get_settings()
    with observability.span(
        "rerank",
        input={
            "question": question,
            "model": settings.rerank_model,
            "candidates": len(passages),
            "top_n": settings.retrieval_top_k,
        },
    ) as rerank_span:
        try:
            ranked = await reranker.rerank(
                question, [p.rerank_text for p in passages], top_n=settings.retrieval_top_k
            )
        except reranker.RerankUnavailable as exc:
            logger.warning("Rerank unavailable, using dense order (%s)", exc)
            retrieval.rerank_error = str(exc)
            rerank_span.update(output=None, error=str(exc), fell_back_to="dense order")
            return passages

        reordered: list[Passage] = []
        rows: list[dict] = []
        for rank, (index, score) in enumerate(ranked, start=1):
            if index >= len(passages):
                continue
            passage = passages[index]
            passage.reranked = True
            passage.rerank_score = score
            reordered.append(passage)
            rows.append(
                {
                    "rank": rank,
                    "was_rank": index + 1,  # its position in the dense order
                    "chunk_id": passage.chunk_id,
                    "location": passage.location,
                    "rerank_score": round(score, 4) if score is not None else None,
                    "dense_score": round(passage.score, 4),
                    "snippet": passage.text[:TRACE_SNIPPET_CHARS],
                }
            )

        retrieval.reranked = True
        rerank_span.update(
            output=rows,
            returned=len(reordered),
            order_changed=any(row["rank"] != row["was_rank"] for row in rows),
        )
        return reordered


async def _hydrate(points) -> list[Passage]:
    """Turn Qdrant hits into passages, reading canonical text from Postgres.

    The payload carries a copy of the text for debugging, but Postgres is the
    source of truth. Rows missing from Postgres are dropped rather than cited from a stale vector.
    """
    by_id = {str(point.id): point for point in points}
    if not by_id:
        return []

    async with session_scope() as db:
        rows = (
            await db.execute(select(ChunkRow).where(ChunkRow.id.in_(list(by_id))))
        ).scalars()
        chunks = {row.id: row for row in rows}

    passages: list[Passage] = []
    for chunk_id, point in by_id.items():
        row = chunks.get(chunk_id)
        if row is None: # if id not found in postgres, skip it
            logger.warning("Vector %s has no chunk row; skipping (stale index?)", chunk_id)
            continue
        passages.append(
            Passage(
                chunk_id=row.id,
                document_id=row.document_id,
                company=row.company,
                fiscal_year=row.fiscal_year,
                page_start=row.page_start,
                page_end=row.page_end,
                kind=row.kind,
                heading_path=list(row.heading_path or []),
                text=row.text,
                score=float(point.score),
                bbox=row.bbox,
            )
        )

    # Qdrant returns best-first; the dict round-trip preserves that, but sort explicitly so the contract does not depend on it.
    passages.sort(key=lambda p: -p.score)
    return passages
