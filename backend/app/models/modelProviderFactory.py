"""Abstract Factory interface for model providers.

Each concrete factory corresponds to one provider (OpenAI, Azure, Anthropic…)
and knows how to build that provider's chat and embedding clients. Callers only
ever receive LangChain's `BaseChatModel` / `Embeddings` interfaces, so swapping
providers never reaches past this package.
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass

from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel

@dataclass(frozen=True, slots=True)
class ProviderHealth:
    """Result of probing a provider without generating anything.

    Surfaced on /api/health so a stopped daemon or a model that was never
    pulled shows up as a clear message, rather than as a stack trace halfway
    through a stream.
    """

    provider: str
    model: str
    reachable: bool
    model_available: bool
    detail: str = ""

    @property
    def ok(self) -> bool:
        return self.reachable and self.model_available


class ModelProviderFactory(ABC):
    """Abstract Factory for creating families of related models."""

    name: str = "unknown"

    @abstractmethod
    def create_chat_model(self) -> BaseChatModel:
        """Creates a chat model instance."""

    @abstractmethod
    def create_embedding_model(self) -> Embeddings:
        """Creates an embedding model instance."""

    async def health(self) -> ProviderHealth:
        """Check the provider is usable.

        Not abstract: a new provider can be added without implementing a probe,
        and simply reports 'unknown' until it does.
        """
        return ProviderHealth(
            provider=self.name,
            model="",
            reachable=True,
            model_available=True,
            detail="No health probe implemented for this provider.",
        )


class ProviderNotAvailableError(RuntimeError):
    """Raised when the configured provider has no implementation yet."""
