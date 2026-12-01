"""Provider selection"""
from __future__ import annotations
import pytest
from langchain_openai import (
    AzureChatOpenAI,
    AzureOpenAIEmbeddings,
    ChatOpenAI,
    OpenAIEmbeddings,
)

from app.core.config import Settings
from app.ingest.pipeline import compute_pipeline_version
from app.models.azureOpenAi import AzureOpenAiFactory
from app.models.manager import (
    ModelManager
)
from app.models.modelProviderFactory import ProviderNotAvailableError
from app.models.openAi import OpenAiFactory

#: Shape of a real Azure resource root: no scheme-relative path, no /v1.
ENDPOINT = "https://contoso-openai.openai.azure.com"

def settings(**overrides) -> Settings:
    """A Settings built from defaults plus overrides, ignoring any .env."""
    return Settings(_env_file=None, **overrides)


@pytest.fixture(autouse=True)
def _reset_manager():
    ModelManager.reset()
    yield
    ModelManager.reset()

def _use(monkeypatch, config: Settings, *modules: str) -> None:
    for module in modules:
        monkeypatch.setattr(module + ".get_settings", lambda cfg=config: cfg)

def test_embeddings_follow_the_chat_provider_when_unset():
    assert settings(llm_provider="azure").effective_embedding_provider == "azure"
    assert settings(llm_provider="openai").effective_embedding_provider == "openai"

def test_split_providers_build_two_factories(monkeypatch):
    config = settings(
        llm_provider="azure",
        embedding_model_provider="openai",
        azure_openai_endpoint=ENDPOINT,
        azure_openai_api_key="azure-key",
    )
    _use(monkeypatch, config, "app.models.manager")

    manager = ModelManager()
    assert isinstance(manager.provider_factory, AzureOpenAiFactory)
    assert isinstance(manager.embedding_factory, OpenAiFactory)

def test_matching_providers_share_one_factory(monkeypatch):
    config = settings(llm_provider="openai", embedding_model_provider="openai")
    _use(monkeypatch, config, "app.models.manager")

    manager = ModelManager()
    assert manager.embedding_factory is manager.provider_factory

def test_openai_factory_still_builds_both_clients(monkeypatch):
    config = settings(llm_provider="openai", llm_api_key="sk-test")
    _use(monkeypatch, config, "app.models.openAi")

    factory = OpenAiFactory()
    assert isinstance(factory.create_chat_model(), ChatOpenAI)
    assert isinstance(factory.create_embedding_model(), OpenAIEmbeddings)

def test_azure_chat_model_addresses_a_deployment(monkeypatch):
    config = settings(
        llm_provider="azure",
        llm_model="gpt-4o",
        azure_openai_endpoint=ENDPOINT,
        azure_openai_api_key="azure-key",
        azure_openai_chat_deployment="my-gpt4o-deployment",
        azure_openai_api_version="2024-10-21",
    )
    _use(monkeypatch, config, "app.models.azureOpenAi")

    model = AzureOpenAiFactory().create_chat_model()
    assert isinstance(model, AzureChatOpenAI)
    assert model.deployment_name == "my-gpt4o-deployment"
    assert model.openai_api_version == "2024-10-21"
    assert model.model_name == "gpt-4o"

def test_azure_deployment_defaults_to_the_model_name():
    config = settings(llm_model="gpt-4o", embedding_model="text-embedding-3-small")
    assert config.azure_chat_deployment == "gpt-4o"
    assert config.azure_embedding_deployment == "text-embedding-3-small"

def test_one_azure_key_serves_both_models():
    config = settings(azure_openai_api_key="shared-key")
    assert config.azure_chat_api_key == "shared-key"
    assert config.azure_embedding_api_key == "shared-key"

    split = settings(azure_openai_api_key="shared-key", llm_api_key="chat-key")
    assert split.azure_chat_api_key == "chat-key"
    assert split.azure_embedding_api_key == "shared-key"

def test_azure_embeddings_batch_within_the_service_limit(monkeypatch):
    config = settings(
        llm_provider="azure",
        embedding_model="text-embedding-3-small",
        azure_openai_endpoint=ENDPOINT,
        azure_openai_api_key="azure-key",
    )
    _use(monkeypatch, config, "app.models.azureOpenAi")

    model = AzureOpenAiFactory().create_embedding_model()
    assert isinstance(model, AzureOpenAIEmbeddings)
    assert model.deployment == "text-embedding-3-small"
    assert model.chunk_size == 16

def test_missing_azure_endpoint_fails_at_construction(monkeypatch):
    config = settings(llm_provider="azure", azure_openai_api_key="azure-key")
    _use(monkeypatch, config, "app.models.azureOpenAi")

    factory = AzureOpenAiFactory()
    for build in (factory.create_chat_model, factory.create_embedding_model):
        with pytest.raises(ProviderNotAvailableError) as exc:
            build()
        assert "AZURE_OPENAI_ENDPOINT" in str(exc.value)

def test_missing_azure_key_names_the_variable_to_set(monkeypatch):
    config = settings(llm_provider="azure", azure_openai_endpoint=ENDPOINT)
    _use(monkeypatch, config, "app.models.azureOpenAi")

    with pytest.raises(ProviderNotAvailableError) as exc:
        AzureOpenAiFactory().create_chat_model()
    assert "LLM_API_KEY" in str(exc.value)
