"""Application configs"""
from __future__ import annotations

import types
import typing
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]

#: "openai" also covers any server speaking the OpenAI API — vLLM, LM Studio —
#: reached by pointing LLM_HOST_URL at it. There is no separate local provider,
#: because there is nothing for one to do.
ChatProviderName = Literal["anthropic", "openai", "azure", "gemini"]
EmbeddingProviderName = Literal["openai", "azure"]
ParserName = Literal["docling", "llamaparse"]

_BLANK_IS_MEANINGLESS = frozenset({"llm_model", "embedding_model"})

def _accepts_blank_string(annotation) -> bool:
    if annotation is str:
        return True
    if typing.get_origin(annotation) in (typing.Union, types.UnionType):
        return any(arg is str for arg in typing.get_args(annotation))
    return False

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", Path(".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- app ---
    app_name: str = "Annual Report RAG"
    app_port: int = 8000
    environment: Literal["local", "docker", "test"] = "local"
    log_level: str = "INFO"

    # Vite dev server + the built frontend served from the same origin.
    # Browsers treat localhost and 127.0.0.1 
    # as completely different origins. You need both to avoid tricky frontend errors
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    # --- LLM ---
    llm_provider: ChatProviderName = "openai"
    llm_model: str = "gpt-4o"
    llm_api_key: str = ""
    # None => api.openai.com. Any other value points the same OpenAI-compatible
    # client at a local server (vLLM, LM Studio).
    llm_host_url: str | None = None
    llm_temperature: float = 0
    llm_reasoning_effort: str = ""
    llm_timeout_seconds: float = 180.0

    # --- Evaluation judge (RAGAS) ---
    # The model that scores answers in `app.evaluation`. Each blank value falls
    # back to the matching LLM_* setting, so by default the app grades itself.
    # A stronger, different model gives a less biased score.
    eval_judge_model: str = ""
    eval_judge_api_key: str = ""
    eval_judge_host_url: str | None = None

    # --- Embedding Model ---
    # set this value
    embedding_model_provider: EmbeddingProviderName | None = None
    embedding_model: str = "text-embedding-3-small"
    embedding_model_api_key: str = ""
    embedding_host_url: str | None = None

    # Send raw strings rather than client-side token IDs. Required for local
    # servers, whose tokenisers are not tiktoken — posting tiktoken IDs to
    # nomic-embed-text-v1.5 fails with "Token id N is out of vocabulary".
    # Safe against OpenAI too, because max_chunk_chars keeps every chunk far
    # inside the model's window; set False only if you raise that ceiling and
    # want the client to split long inputs for you.
    embedding_send_raw_text: bool = True

    # Task prefixes, applied by the wrapper in app/models/prefixedEmbeddings.py.
    # A property of the *model*, not the provider: nomic-embed-text-v1.5 is
    # trained with them and loses retrieval quality without, while OpenAI's
    # models have no such notion and would embed the literal string. Empty is a
    # true no-op, which is why that is the default.
    #
    #   nomic:  EMBEDDING_DOCUMENT_PREFIX="search_document: "
    #           EMBEDDING_QUERY_PREFIX="search_query: "
    #   OpenAI: leave both blank
    embedding_document_prefix: str = ""
    embedding_query_prefix: str = ""

    # --- Azure OpenAI ---
    # Only read when a provider is set to "azure". Azure is OpenAI's API behind
    # a different address scheme, so the model fields above still apply — these
    # supply the three things Azure needs that OpenAI does not.
    #
    # The endpoint is the resource root, WITHOUT a path:
    #   https://<resource>.openai.azure.com
    # not the /v1 suffix LLM_HOST_URL takes. LLM_HOST_URL is deliberately not
    # accepted as a fallback, because the two want different shapes and a
    # near-miss URL fails as a 404 much later.
    azure_openai_endpoint: str = ""
    # Used for whichever of LLM_API_KEY / EMBEDDING_MODEL_API_KEY is blank, so
    # one key can serve both without repeating it.
    azure_openai_api_key: str = ""
    # Azure pins behaviour to a dated API version rather than to the client
    # library, so this is required on every call.
    azure_openai_api_version: str = "2024-10-21"
    # Azure addresses a *deployment*, not a model — the name you chose when you
    # created it, which lives in the URL path. Blank falls back to LLM_MODEL /
    # EMBEDDING_MODEL, since naming the deployment after the model is both the
    # portal's suggestion and the common case.
    azure_openai_chat_deployment: str = ""
    azure_openai_embedding_deployment: str = ""
    # Separate endpoint/version for embeddings, blank => the chat ones. Same
    # reason EMBEDDING_HOST_URL exists: the embedding deployment is often in a
    # different resource or region than the chat one.
    azure_openai_embedding_endpoint: str = ""
    azure_openai_embedding_api_version: str = ""
    # Inputs per embedding request. Azure's per-request array limit is lower
    # than OpenAI's and varies by deployment and API version — 16 is the value
    # every deployment accepts. Raise it for throughput once you know yours
    # allows more.
    azure_embedding_batch_size: int = 16

    # --- retrieval ---
    # Total chunks to be pulled out of qdrant db
    retrieval_candidates: int = 50
    # Final chunks out of reranker to be sent to the LLM. Each is up to max_chunk_chars, so
    # this is the real context budget.
    retrieval_top_k: int = 20

    # Cross-encoder reranking. Off by default so the chat path works without a
    # second inference server running; turn it on once the recipe is up.
    rerank_enabled: bool = False
    rerank_host_url: str | None = None
    rerank_model: str = "baai/bge-reranker-v2-m3"
    # Unnecessary over a LAN or tunnel; set it if the reranker is ever bound to
    # a routable interface.
    rerank_model_api_key: str = ""
    # bge-reranker-v2-m3 is served with
    # max_model_len 8192, comfortably more than max_chunk_chars, so in practice
    # this never fires — it exists so a smaller reranker cannot silently drop
    # the tail of a passage.
    rerank_max_chars: int = 8192

    # --- parsing ---
    parser_provider: ParserName = "docling"
    # OCR roughly triples parse time; every report in scope is born-digital.
    docling_do_ocr: bool = False
    # "auto" picks MPS on Apple Silicon, CUDA on an NVIDIA box, else CPU.
    docling_device: Literal["auto", "cpu", "mps", "cuda"] = "auto"

    # --- chunking ---
    chunk_target_chars: int = 1800
    chunk_overlap_chars: int = 200
    # Hard ceiling for any single chunk. A character budget standing in for the
    # embedding model's token window (nomic-embed-text: 2048 tokens). Financial
    # tables run near two characters per token, so 4000 stays inside the window
    # for the densest content rather than being tuned to prose.
    max_chunk_chars: int = 4000

    # --- extraction ---
    # Run extraction as the last ingestion stage. Turn it off to ingest a batch
    # of reports quickly and extract afterwards.
    extract_on_ingest: bool = True
    # How many FTEs and sustainability elements needs to be extracted. Setting large value here will consume more resources and extraction runs longer. Setting too low will result in not extracting all points.
    extract_max_candidates: int = 50
    # Passages extracted in parallel.
    #
    # vLLM batches, so serialising throws the batching away: measured on the
    # DGX Spark, 8 passages took 98s serially and 56s at concurrency 8. The
    # speed-up is under-linear because the GB10 is memory-bandwidth-bound, but
    # it roughly halves an extraction run. Drop to 1 for a server that handles
    # one request at a time.
    extract_concurrency: int = 8

    # --- storage ---
    data_dir: Path = REPO_ROOT / "data"
    reports_dir: Path = REPO_ROOT / "data" / "reports"

    # --- uploads ---
    # Hard ceiling on one uploaded PDF. Enforced twice: by the request-size
    # middleware before the multipart body is spooled anywhere, and again while
    # the file is streamed to disk.
    max_upload_bytes: int = 200 * 1024 * 1024
    # Size of each read/write while streaming an upload to disk.
    upload_chunk_bytes: int = 1024 * 1024

    database_url: str | None = None
    qdrant_url: str | None = None  # None => embedded on-disk mode
    # Qdrant rejects a JSON body over 32 MB. Vectors are written in batches sized under this, because a 434-page filing serialises to ~40 MB in one
    # request and the server refuses it after time spent on parsing.
    qdrant_upsert_max_bytes: int = 16 * 1024 * 1024
    # A second ceiling on request size. Bytes are the binding constraint, but a
    # document of very small chunks would otherwise send one enormous request.
    qdrant_upsert_batch_size: int = 512
    qdrant_path: Path = REPO_ROOT / "data" / "qdrant"
    qdrant_collection: str = "annual_reports"

    @model_validator(mode="before")
    @classmethod
    def _blank_means_unset(cls, values):
        if not isinstance(values, dict):
            return values
        return {
            name: value
            for name, value in values.items()
            if not (
                value == ""
                and name in cls.model_fields
                and (
                    name in _BLANK_IS_MEANINGLESS
                    or not _accepts_blank_string(cls.model_fields[name].annotation)
                )
            )
        }

    @model_validator(mode="after")
    def _default_database_url(self) -> Settings:
        if not self.database_url:
            self.database_url = f"sqlite+aiosqlite:///{(self.data_dir / 'app.db').resolve()}"
        return self

    @model_validator(mode="after")
    def _blank_host_url_means_openai(self) -> Settings:
        if not self.llm_host_url:
            self.llm_host_url = None
        if not self.embedding_host_url:
            self.embedding_host_url = None
        return self

    @property
    def is_postgres(self) -> bool:
        return bool(self.database_url and self.database_url.startswith("postgresql"))

    @property
    def effective_embedding_provider(self) -> str:
        """Provider serving embeddings — EMBEDDING_MODEL_PROVIDER, else the chat one."""
        return self.embedding_model_provider or self.llm_provider

    @property
    def azure_chat_deployment(self) -> str:
        return self.azure_openai_chat_deployment or self.llm_model

    @property
    def azure_embedding_deployment(self) -> str:
        return self.azure_openai_embedding_deployment or self.embedding_model

    @property
    def azure_chat_api_key(self) -> str:
        return self.llm_api_key or self.azure_openai_api_key

    @property
    def azure_embedding_api_key(self) -> str:
        return self.embedding_model_api_key or self.azure_openai_api_key

    @property
    def azure_embedding_endpoint(self) -> str:
        return self.azure_openai_embedding_endpoint or self.azure_openai_endpoint

    @property
    def azure_embedding_api_version(self) -> str:
        return self.azure_openai_embedding_api_version or self.azure_openai_api_version

    # --- observability ---
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_host: str = "http://localhost:3000"

@lru_cache
def get_settings() -> Settings:
    return Settings()
