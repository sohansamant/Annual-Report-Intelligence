"""Langfuse tracing.

Tracing is optional and off by default
"""
from __future__ import annotations
import logging
from contextlib import contextmanager
from functools import lru_cache
from typing import Any

from app.core.config import get_settings

logger = logging.getLogger(__name__)

@lru_cache(maxsize=1)
def _client():
    """The Langfuse client, or None when tracing is not configured."""
    settings = get_settings()
    if not (settings.langfuse_public_key and settings.langfuse_secret_key):
        logger.info("Langfuse keys absent — tracing disabled")
        return None

    try:
        from langfuse import Langfuse

        client = Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key,
            host=settings.langfuse_host,
        )
    except Exception as exc:
        logger.warning("Langfuse unavailable (%s); tracing disabled", exc)
        return None

    logger.info("Langfuse tracing enabled -> %s", settings.langfuse_host)
    return client


def is_enabled() -> bool:
    return _client() is not None


def langchain_handler():
    """Callback that traces LangChain LLM calls, or None when disabled."""
    if _client() is None:
        return None
    try:
        from langfuse.langchain import CallbackHandler

        return CallbackHandler()
    except Exception as exc:
        logger.warning("Langfuse LangChain handler unavailable (%s)", exc)
        return None

def callbacks() -> dict[str, Any]:
    handler = langchain_handler()
    return {"config": {"callbacks": [handler]}} if handler else {}

@contextmanager
def span(name: str, kind: str = "span", **attributes: Any):
    """Record one stage of the pipeline.
    """
    client = _client()
    if client is None:
        yield _NoopSpan()
        return

    try:
        with client.start_as_current_observation(name=name, as_type=kind) as active:
            recorder = _Span(client, active)
            if attributes:
                recorder.update(**attributes)
            yield recorder
    except Exception as exc:  # noqa: BLE001 - tracing must not break the request
        logger.warning("Tracing span %r failed (%s); continuing untraced", name, exc)
        yield _NoopSpan()

_OBSERVATION_FIELDS = frozenset({"input", "output", "level", "status_message"})

class _NoopSpan:
    def update(self, **_: Any) -> None:
        return None

    def score(self, *_: Any, **__: Any) -> None:
        return None

class _Span:
    def __init__(self, client, active) -> None:
        self._client = client
        self._active = active

    def update(self, **attributes: Any) -> None:
        """Attach to the span. `input`/`output` land as themselves; rest is metadata."""
        fields = {k: v for k, v in attributes.items() if k in _OBSERVATION_FIELDS}
        metadata = {k: v for k, v in attributes.items() if k not in _OBSERVATION_FIELDS}
        if metadata:
            fields["metadata"] = metadata
        if not fields:
            return
        try:
            self._active.update(**fields)
        except Exception:
            logger.debug("Could not attach span attributes", exc_info=True)

    def score(self, name: str, value: float, comment: str = "") -> None:
        try:
            self._client.score_current_span(name=name, value=value, comment=comment)
        except Exception:
            logger.debug("Could not attach span score", exc_info=True)

def update_current_trace(**attributes: Any) -> None:
    """Tag the whole trace, so a run is findable by company/year/session."""
    client = _client()
    if client is None:
        return
    try:
        client.update_current_trace(**attributes)
    except Exception:
        logger.debug("Could not update current trace", exc_info=True)


def flush() -> None:
    client = _client()
    if client is not None:
        try:
            client.flush()
        except Exception:
            logger.debug("Langfuse flush failed", exc_info=True)


def reset_cache() -> None:
    clear = getattr(_client, "cache_clear", None)
    if clear is not None:
        clear()
