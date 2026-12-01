"""Cross-encoder reranking, optional.

Off by default (`RERANK_ENABLED`), because the stage has to be optional. 
When disabled or unreachable, retrieval falls back to dense order and says so in the log rather than failing the turn.
"""
from __future__ import annotations

import logging
import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_TIMEOUT_SECONDS = 60.0

class RerankUnavailable(RuntimeError):
    """The reranker was asked for but could not be used."""

def _headers() -> dict[str, str]:
    key = get_settings().rerank_model_api_key
    return {"Authorization": f"Bearer {key}"} if key else {}

async def rerank(
    query: str, documents: list[str], *, top_n: int | None = None
) -> list[tuple[int, float | None]]:

    settings = get_settings()
    if not documents:
        return []

    url = (settings.rerank_host_url or "").rstrip("/")
    if not url:
        raise RerankUnavailable("RERANK_ENABLED is set but RERANK_HOST_URL is empty.")

    # Truncated to the model's window before sending, if the reranker has small context window. Quality can be affected
    budget = settings.rerank_max_chars
    payload = {
        "model": settings.rerank_model,
        "query": query[:budget],
        "documents": [d[:budget] for d in documents],
    }
    if top_n:
        payload["top_n"] = top_n

    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS) as client:
            response = await client.post(f"{url}/rerank", json=payload, headers=_headers())
            response.raise_for_status()
            body = response.json()
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            # Almost always a model-name mismatch rather than a missing route:
            # vLLM 404s when the requested model is not the one it is serving.
            raise RerankUnavailable(
                f"{url} has no model {settings.rerank_model!r} (HTTP 404). "
                f"Check RERANK_MODEL against what {url}/models reports."
            ) from exc
        raise RerankUnavailable(
            f"Rerank via {url} failed with HTTP {exc.response.status_code}: "
            f"{exc.response.text[:200]}"
        ) from exc
    except Exception as exc:
        raise RerankUnavailable(
            f"Cannot rerank via {url} ({exc.__class__.__name__}: {exc}). "
            f"Is the {settings.rerank_model!r} recipe running?"
        ) from exc

    results = body.get("results")
    if not isinstance(results, list):
        raise RerankUnavailable(f"Unexpected rerank response shape: {str(body)[:200]}")

    ordered = sorted(results, key=lambda r: r.get("relevance_score", 0.0), reverse=True)
    ranked: list[tuple[int, float | None]] = [
        (r["index"], float(r.get("relevance_score", 0.0)))
        for r in ordered
        if isinstance(r.get("index"), int)
    ]

    # Anything the server dropped keeps its dense order at the tail, so a
    # partial response degrades rather than losing passages. Scored as None
    # rather than 0.0 — it was never scored, and saying "0.0" in a trace would
    # read as "the reranker judged this irrelevant".
    scored = {index for index, _ in ranked}
    missing: list[tuple[int, float | None]] = [
        (i, None) for i in range(len(documents)) if i not in scored
    ]
    return (ranked + missing)[: top_n or len(documents)]


async def health() -> dict:
    """Probe without scoring anything."""
    settings = get_settings()
    if not settings.rerank_enabled:
        return {"enabled": False, "reachable": False, "detail": "RERANK_ENABLED is false."}

    url = (settings.rerank_host_url or "").rstrip("/")
    if not url:
        return {"enabled": True, "reachable": False, "detail": "RERANK_HOST_URL is empty."}

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(f"{url}/models", headers=_headers())
            response.raise_for_status()
            served = {m.get("id", "") for m in response.json().get("data", [])}
    except Exception as exc:
        return {
            "enabled": True,
            "reachable": False,
            "detail": f"Cannot reach {url} ({exc.__class__.__name__}).",
        }

    if settings.rerank_model not in served:
        return {
            "enabled": True,
            "reachable": True,
            "detail": (
                f"{url} serves {', '.join(sorted(served)) or 'nothing'}, "
                f"not {settings.rerank_model!r}."
            ),
        }
    return {"enabled": True, "reachable": True, "model": settings.rerank_model}
