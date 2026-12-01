"""Liveness and capability report."""
from __future__ import annotations

from app import __version__
from app.core.config import get_settings
from app.ingest import vectorstore
from app.parsers import probe_parser
from app.rag.reranker import health as rerank_health
from app.schemas import HealthResponse


async def check_health() -> HealthResponse:
    settings = get_settings()
    parser = probe_parser()
    return HealthResponse(
        status="ok",
        version=__version__,
        environment=settings.environment,
        llm_provider=settings.llm_provider,
        llm_model=settings.llm_model,
        embedding_provider=settings.effective_embedding_provider,
        embedding_model=settings.embedding_model,
        parser=parser.parser,
        parser_ready=parser.ready,
        parser_detail=parser.detail,
        database="postgres",
        vector_store=await vectorstore.health(),
        data_source="database",
        retrieval_connected=True,
        reranker=await rerank_health(),
    )
