"""ModelManager — the single place a provider is chosen.

Adding a provider later is one entry in `FACTORY_REGISTRY` plus its module in
this package. Nothing else in the application changes, because callers only
receive LangChain's `BaseChatModel` / `Embeddings` interfaces.
"""
from __future__ import annotations

import logging

from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel

from app.core.config import get_settings
from app.models.azureOpenAi import AzureOpenAiFactory
from app.models.modelProviderFactory import (
    ModelProviderFactory,
    ProviderNotAvailableError,
)
from app.models.openAi import OpenAiFactory
from app.models.prefixedEmbeddings import wrap_with_prefixes

logger = logging.getLogger(__name__)

# Providers with a working implementation.
#
# "openai" covers any server speaking the OpenAI API, which is most of them —
# vLLM, LM Studio — so a local setup needs no provider of its own, only
# LLM_HOST_URL pointed at it.
FACTORY_REGISTRY: dict[str, type[ModelProviderFactory]] = {
    "OPENAI": OpenAiFactory,
    "AZURE": AzureOpenAiFactory,
}

# Recognised in config but not built yet.".
PLANNED_PROVIDERS: dict[str, str] = {
    "ANTHROPIC": "planned — Claude via langchain-anthropic",
    "GEMINI": "planned — langchain-google-genai",
}


def _resolve_factory(provider: str, env_var: str) -> type[ModelProviderFactory]:
    """Look up a provider, or explain what to set instead.
    """
    key = provider.upper()
    factory_class = FACTORY_REGISTRY.get(key)
    if factory_class is not None:
        return factory_class

    available = ", ".join(sorted(name.lower() for name in FACTORY_REGISTRY))
    if key in PLANNED_PROVIDERS:
        raise ProviderNotAvailableError(
            f"{env_var}={provider.lower()!r} is {PLANNED_PROVIDERS[key]}, and is not "
            f"implemented yet. Set {env_var} to one of: {available}."
        )
    raise ProviderNotAvailableError(
        f"Unknown {env_var}={provider.lower()!r}. Available: {available}. "
        f"Planned: {', '.join(sorted(p.lower() for p in PLANNED_PROVIDERS))}."
    )

class ModelManager:
    """Singleton providing access to the configured chat and embedding models."""

    _instance = None

    def __new__(cls):
        """Ensures that only one instance of ModelManager is ever created."""
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self) -> None:
        """
        Initializes the ModelManager, selecting and creating the appropriate
        model provider factory based on environment variables.
        """
        if getattr(self, "_initialized", False):
            return

        settings = get_settings()
        chat_provider = settings.llm_provider
        embedding_provider = settings.effective_embedding_provider

        self.provider_factory: ModelProviderFactory = _resolve_factory(
            chat_provider, "LLM_PROVIDER"
        )()
        self.embedding_factory: ModelProviderFactory = (
            self.provider_factory
            if embedding_provider.upper() == chat_provider.upper()
            else _resolve_factory(embedding_provider, "EMBEDDING_MODEL_PROVIDER")()
        )

        logger.info(
            "Initializing ModelManager — chat: %s, embeddings: %s",
            chat_provider,
            embedding_provider,
        )
        self._chat_model: BaseChatModel | None = None
        self._embedding_model: Embeddings | None = None
        self._initialized = True

    def get_chat_model(self) -> BaseChatModel:
        """Gets a chat model instance from the configured provider."""
        if self._chat_model is None:
            self._chat_model = self.provider_factory.create_chat_model()
        return self._chat_model

    def get_embedding_model(self) -> Embeddings:
        """Gets an embedding model instance from the configured provider.

        Task prefixes are applied here rather than inside each factory, so a
        model that needs them gets them regardless of which provider serves it —
        nomic-embed-text-v1.5 behaves the same whichever provider serves it.
        With both prefixes empty the wrapper is skipped entirely.
        """
        if self._embedding_model is None:
            settings = get_settings()
            self._embedding_model = wrap_with_prefixes(
                self.embedding_factory.create_embedding_model(),
                document_prefix=settings.embedding_document_prefix,
                query_prefix=settings.embedding_query_prefix,
            )
        return self._embedding_model

    @classmethod
    def reset(cls) -> None:
        """Test hook — drop the singleton so settings changes take effect."""
        cls._instance = None


# --- Application-wide access point -----------------------------------------
#
# Resolved on first use rather than at import time, so an unimplemented
# provider surfaces as a handled startup error instead of an import crash.

def get_manager() -> ModelManager:
    return ModelManager()


def getLLM() -> BaseChatModel:
    """Gets a chat model instance from the configured provider."""
    return get_manager().get_chat_model()


def loadEmbeddingModel() -> Embeddings:
    """Gets an embedding model instance from the configured provider."""
    return get_manager().get_embedding_model()
