"""Health check."""
from __future__ import annotations

from fastapi import APIRouter

from app.schemas import HealthResponse
from app.services import health_service

router = APIRouter(tags=["meta"])


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Capability details: probes the parser, Qdrant and the reranker.

    Can take seconds when a model server is unreachable, so it is for humans
    and the UI's status dot — container health checks use `/health/live`.
    """
    return await health_service.check_health()


@router.get("/health/live")
async def live() -> dict[str, str]:
    """Liveness: the process is up and serving. Touches nothing external."""
    return {"status": "ok"}
