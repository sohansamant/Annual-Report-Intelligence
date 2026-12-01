"""Aggregates every route module under the `/api` prefix."""
from fastapi import APIRouter

from app.api.routes import chat, documents, extractions, health

api_router = APIRouter(prefix="/api")
api_router.include_router(health.router)
api_router.include_router(chat.router)
api_router.include_router(documents.router)
api_router.include_router(extractions.router)
