"""Azure OpenAI provider.

The same models as `openAi.py`, reached through a different address scheme.
Azure replaces the single `base_url` + `model` pair with four things:

    endpoint      https://<resource>.openai.azure.com   (no /v1, no path)
    deployment    the name you gave the model when you created it
    api-version   a date; Azure pins behaviour to it, not to the client
    api-key       an `api-key` header rather than `Authorization: Bearer`

Only the first three are visible here — the client handles the header. The
model fields (temperature, timeout, reasoning effort, task prefixes) are shared
with the OpenAI path deliberately: they describe the model, and the model is
the same one, so switching providers must not change how it is asked.

Nothing else in the application knows this file exists. Callers receive
LangChain's `BaseChatModel` / `Embeddings`, exactly as they do for OpenAI.
"""
from __future__ import annotations

from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel
from langchain_openai import AzureChatOpenAI, AzureOpenAIEmbeddings

from app.core.config import get_settings
from app.models.modelProviderFactory import ModelProviderFactory, ProviderNotAvailableError


def _require(value: str, env_var: str, role: str) -> str:
    """Fail at construction with the name of the variable to set.
    """
    if not value:
        raise ProviderNotAvailableError(
            f"{env_var} is required for the Azure {role} model but is not set. "
            "Find it in the Azure portal under your OpenAI resource → "
            "Keys and Endpoint."
        )
    return value


class AzureOpenAiFactory(ModelProviderFactory):
    """Concrete factory for Azure-hosted OpenAI models."""

    name = "azure"

    def create_chat_model(self) -> BaseChatModel:
        settings = get_settings()
        kwargs = {}
        # Same rule as the OpenAI factory: valid on reasoning deployments,
        # rejected with a 400 by the rest, so it is only ever sent when asked
        # for.
        if settings.llm_reasoning_effort:
            kwargs["reasoning_effort"] = settings.llm_reasoning_effort

        return AzureChatOpenAI(
            azure_endpoint=_require(
                settings.azure_openai_endpoint, "AZURE_OPENAI_ENDPOINT", "chat"
            ),
            azure_deployment=settings.azure_chat_deployment,
            model=settings.llm_model,
            api_version=settings.azure_openai_api_version,
            api_key=_require(settings.azure_chat_api_key, "LLM_API_KEY", "chat"),
            temperature=settings.llm_temperature,
            stream_usage=True,
            timeout=settings.llm_timeout_seconds,
            **kwargs,
        )

    def create_embedding_model(self) -> Embeddings:
        settings = get_settings()
        return AzureOpenAIEmbeddings(
            azure_endpoint=_require(
                settings.azure_embedding_endpoint, "AZURE_OPENAI_ENDPOINT", "embedding"
            ),
            azure_deployment=settings.azure_embedding_deployment,
            model=settings.embedding_model,
            api_version=settings.azure_embedding_api_version,
            api_key=_require(
                settings.azure_embedding_api_key, "EMBEDDING_MODEL_API_KEY", "embedding"
            ),
            # Azure serves OpenAI's own models, so client-side tiktoken
            # tokenising is actually correct here — unlike vLLM. The setting is
            # still honoured so one .env can describe either, and raw text is
            # safe against Azure because max_chunk_chars keeps every chunk well
            # inside the window.
            check_embedding_ctx_length=not settings.embedding_send_raw_text,
            # Azure's per-request input array is smaller than OpenAI's and the
            # limit depends on the deployment. See AZURE_EMBEDDING_BATCH_SIZE.
            chunk_size=settings.azure_embedding_batch_size,
            # Plain floats rather than the SDK's negotiated base64, matching
            # the OpenAI factory so both paths decode identically.
            model_kwargs={"encoding_format": "float"},
        )
