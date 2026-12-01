"""Task prefixes for embedding models that were trained with them.

Some embedding models are asymmetric: they expect a short instruction prefix
telling them whether the text is a passage being indexed or a question being
asked. `nomic-embed-text-v1.5` is one — its training used
`search_document: ` and `search_query: `, and omitting them measurably hurts
retrieval. OpenAI's models have no such notion, and would embed the literal
words as content.

Both prefixes default to empty, and `wrap_with_prefixes` returns the original
object untouched in that case, so this is genuinely free when it does not
apply.
"""
from __future__ import annotations
import logging

from langchain_core.embeddings import Embeddings

logger = logging.getLogger(__name__)


class PrefixedEmbeddings(Embeddings):
    """Applies a task prefix before delegating to the real embedding client."""

    def __init__(
        self,
        inner: Embeddings,
        *,
        document_prefix: str = "",
        query_prefix: str = "",
    ) -> None:
        self.inner = inner
        self.document_prefix = document_prefix
        self.query_prefix = query_prefix

    def _documents(self, texts: list[str]) -> list[str]:
        if not self.document_prefix:
            return texts
        return [f"{self.document_prefix}{text}" for text in texts]

    def _query(self, text: str) -> str:
        return f"{self.query_prefix}{text}" if self.query_prefix else text

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self.inner.embed_documents(self._documents(texts))

    async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
        return await self.inner.aembed_documents(self._documents(texts))

    def embed_query(self, text: str) -> list[float]:
        return self.inner.embed_query(self._query(text))

    async def aembed_query(self, text: str) -> list[float]:
        return await self.inner.aembed_query(self._query(text))


def wrap_with_prefixes(
    embeddings: Embeddings, *, document_prefix: str, query_prefix: str
) -> Embeddings:
    """Wrap only when there is something to apply."""
    if not document_prefix and not query_prefix:
        return embeddings

    logger.info(
        "Embedding task prefixes active (document=%r, query=%r)",
        document_prefix,
        query_prefix,
    )
    return PrefixedEmbeddings(
        embeddings, document_prefix=document_prefix, query_prefix=query_prefix
    )
