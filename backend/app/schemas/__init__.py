"""API schemas (Pydantic models), grouped by domain.

The frontend's `src/libs/types.ts` is a hand-kept mirror of these models — if
you change a field here, change it there too.

Everything is re-exported so callers can keep importing from `app.schemas`.
"""
from app.schemas.chat import (
    ChatMessage,
    ChatScope,
    ChatSession,
    CreateSessionRequest,
    SendMessageRequest,
    UnverifiedNumber,
)
from app.schemas.common import Confidence, SourceRef
from app.schemas.document import (
    Document,
    IngestionStatus,
    IngestJob,
    IngestStage,
    UploadResponse,
)
from app.schemas.extraction import (
    PRIMARY_FTE_RULE,
    DocumentExtractions,
    ExtractionRules,
    ExtractionRunResponse,
    FTEDatapoint,
    SustainabilityTarget,
)
from app.schemas.health import HealthResponse

__all__ = [
    "PRIMARY_FTE_RULE",
    "ChatMessage",
    "ChatScope",
    "ChatSession",
    "Confidence",
    "CreateSessionRequest",
    "Document",
    "DocumentExtractions",
    "ExtractionRules",
    "ExtractionRunResponse",
    "FTEDatapoint",
    "HealthResponse",
    "IngestJob",
    "IngestStage",
    "IngestionStatus",
    "SendMessageRequest",
    "SourceRef",
    "SustainabilityTarget",
    "UnverifiedNumber",
    "UploadResponse",
]
