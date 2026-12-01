from __future__ import annotations
import httpx
from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from app.core.config import get_settings
from app.models.modelProviderFactory import ModelProviderFactory, ProviderHealth

_HEALTH_TIMEOUT_SECONDS = 5.0

#: The OpenAI client refuses to construct without an API key, but a local vLLM
#: server ignores whatever it is sent. This keeps the no-key local path working
#: without pretending a key was configured.
_LOCAL_PLACEHOLDER_KEY = "not-needed"

#: Where the OpenAI client goes when no base URL is set. Mirrored here so the
#: health probe reports against the same endpoint the real calls will use.
_OPENAI_DEFAULT_BASE = "https://api.openai.com/v1"


def _api_key(configured: str) -> str:
  return configured or _LOCAL_PLACEHOLDER_KEY

class OpenAiFactory(ModelProviderFactory):
  """Concrete factory for any OpenAI-compatible server.

  Used here against two vLLM instances on the DGX Spark — a chat model and an
  embedding model on separate ports, hence the separate host URLs.
  """

  name = "openai"

  def create_chat_model(self) -> BaseChatModel:
    settings = get_settings()
    kwargs = {}
    # Only sent when configured. It is valid on reasoning models and rejected with a 400 by the rest
    if settings.llm_reasoning_effort:
      kwargs["reasoning_effort"] = settings.llm_reasoning_effort

    return ChatOpenAI(
      model=settings.llm_model,
      # None => api.openai.com. config.py normalises a blank env var to None,
      # because an empty string is treated as a real base URL and 404s.
      base_url=settings.llm_host_url,
      api_key=_api_key(settings.llm_api_key),
      temperature=settings.llm_temperature,
      stream_usage=True,
      # Bounded so a stalled generation surfaces as an error rather than as an
      # ingestion that appears to hang. The client's own default is 600s with
      # retries on top, which is indistinguishable from being stuck.
      timeout=settings.llm_timeout_seconds,
      **kwargs,
    )

  def create_embedding_model(self) -> Embeddings:
    settings = get_settings()
    return OpenAIEmbeddings(
      model=settings.embedding_model,
      base_url=settings.embedding_host_url,
      api_key=_api_key(settings.embedding_model_api_key),
      check_embedding_ctx_length=not settings.embedding_send_raw_text,
      model_kwargs={"encoding_format": "float"},
    )

  async def health(self) -> ProviderHealth:
    """Confirm both endpoints answer and serve the models we asked for.
    """
    settings = get_settings()
    model = settings.llm_model

    chat = await _probe(settings.llm_host_url, model, "chat", settings.llm_api_key)
    if not chat[0] or not chat[1]:
      return ProviderHealth(
        provider=self.name,
        model=model,
        reachable=chat[0],
        model_available=chat[1],
        detail=chat[2],
      )

    embedding = await _probe(
      settings.embedding_host_url,
      settings.embedding_model,
      "embedding",
      settings.embedding_model_api_key,
    )
    if not embedding[0] or not embedding[1]:
      return ProviderHealth(
        provider=self.name,
        model=model,
        reachable=True,
        model_available=False,
        detail=embedding[2],
      )

    return ProviderHealth(
      provider=self.name, model=model, reachable=True, model_available=True
    )


async def _probe(
  host_url: str | None, model: str, role: str, api_key: str = ""
) -> tuple[bool, bool, str]:
  """Ask an OpenAI-compatible server which models it is serving.

  Returns (reachable, model_available, detail). vLLM answers `/v1/models` with
  `{"data": [{"id": ...}]}` — `data`/`id`, which is the OpenAI shape, not the
  `models`/`name` shape this file used to assume.
  """
  # None means the hosted API, the same default the client itself applies.
  base = (host_url or _OPENAI_DEFAULT_BASE).rstrip("/")
  where = host_url or "api.openai.com"
  headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

  try:
    async with httpx.AsyncClient(timeout=_HEALTH_TIMEOUT_SECONDS) as client:
      response = await client.get(f"{base}/models", headers=headers)
      response.raise_for_status()
      payload = response.json()
  except httpx.HTTPStatusError as exc:
    if exc.response.status_code in (401, 403):
      return (
        True,
        False,
        f"{where} rejected the {role} credentials (HTTP {exc.response.status_code}). "
        f"Set {'LLM_API_KEY' if role == 'chat' else 'EMBEDDING_MODEL_API_KEY'}.",
      )
    return (
      False,
      False,
      f"The {role} server at {where} answered HTTP {exc.response.status_code}.",
    )
  except Exception as exc:
    return (
      False,
      False,
      f"Cannot reach the {role} server at {where} ({exc.__class__.__name__}). "
      f"Is a server for {model!r} running there?",
    )

  served = {entry.get("id", "") for entry in payload.get("data", [])}
  if model in served:
    return True, True, ""
  return (
    True,
    False,
    f"{host_url} is up but serves {', '.join(sorted(served)) or 'nothing'}, "
    f"not the configured {role} model {model!r}.",
  )