"""Database table schema.

Postgres is the source of truth. Qdrant holds vectors and a copy of the filter
payload, and is rebuildable from these tables — so a corrupted or re-shaped
collection is recoverable without re-parsing 300-page PDFs.
"""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    declared_attr,
    mapped_column,
    relationship,
)

def utcnow() -> datetime:
    return datetime.now(UTC)

class Base(DeclarativeBase):
    pass

class Document(Base):
    """Ingested PDF.

    `content_sha256` is the natural key: identical bytes are the same document,
    which is what makes re-ingestion idempotent.
    """

    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    content_sha256: Mapped[str] = mapped_column(String(64), unique=True, index=True)

    filename: Mapped[str] = mapped_column(String(512))
    company: Mapped[str] = mapped_column(String(256), index=True)
    fiscal_year: Mapped[int] = mapped_column(Integer, index=True)

    page_count: Mapped[int] = mapped_column(Integer, default=0)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    table_count: Mapped[int] = mapped_column(Integer, default=0)

    status: Mapped[str] = mapped_column(String(32), default="queued", index=True)
    stage_detail: Mapped[str] = mapped_column(String(512), default="")
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    parser_used: Mapped[str] = mapped_column(String(64), default="")
    #: Hash of {parser, parser_version, chunker, embedding model}. A change here means the index is stale and the document must be re-indexed.
    pipeline_version: Mapped[str] = mapped_column(String(128), default="", index=True)

    #: Hash of {extractor model, prompt version, schema version}. Tracked apart from `pipeline_version` because the extraction prompt changes far more often than the index does, and re-extracting must not force a re-parse.
    extraction_version: Mapped[str] = mapped_column(String(128), default="")
    #: All rejected candidates for extraction are stored.
    extraction_rejected: Mapped[int] = mapped_column(Integer, default=0)

    #: Where the PDF lives on disk, so re-indexing never needs a re-upload.
    source_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    parse_seconds: Mapped[float] = mapped_column(Float, default=0.0)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
    ingested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    chunks: Mapped[list["Chunk"]] = relationship(
        back_populates="document", cascade="all, delete-orphan", lazy="selectin"
    )

    __table_args__ = (
        # Multiple years of the same company must coexist and hence we can make "scope this question to FY2024" answerable.
        UniqueConstraint("company", "fiscal_year", "content_sha256", name="uq_company_year_hash"),
        Index("ix_documents_company_year", "company", "fiscal_year"),
    )

class Chunk(Base):
    """An embedded unit of content with the provenance to cite it."""

    __tablename__ = "chunks"

    #: Deterministic uuid5 of (doc hash, page, index, pipeline version), so re-ingestion upserts over the same rows and Qdrant points.
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    document_id: Mapped[str] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )

    #: Position within the document, for stable ordering and neighbour lookup.
    ordinal: Mapped[int] = mapped_column(Integer)

    kind: Mapped[str] = mapped_column(String(32), default="text", index=True)
    text: Mapped[str] = mapped_column(Text)
    #: Text actually embedded — heading path prepended. A retrieval result can be explained, and so re-embedding is reproducible.
    embed_text: Mapped[str] = mapped_column(Text)

    page_start: Mapped[int] = mapped_column(Integer, index=True)
    page_end: Mapped[int] = mapped_column(Integer)
    bbox: Mapped[list | None] = mapped_column(JSON, nullable=True)
    heading_path: Mapped[list] = mapped_column(JSON, default=list)
    page_map: Mapped[list] = mapped_column(JSON, default=list)

    #: Denormalised from the parent so Qdrant payload filters and SQL filters agree without a join on every query and Qdrant has no joins at all.
    company: Mapped[str] = mapped_column(String(256), index=True)
    fiscal_year: Mapped[int] = mapped_column(Integer, index=True)

    table_rows: Mapped[int | None] = mapped_column(Integer, nullable=True)
    table_cols: Mapped[int | None] = mapped_column(Integer, nullable=True)
    char_count: Mapped[int] = mapped_column(Integer, default=0)
    indexed: Mapped[bool] = mapped_column(Boolean, default=False, index=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    document: Mapped[Document] = relationship(back_populates="chunks") # links two model attributes together to create a two-way (bidirectional) relationship

    __table_args__ = (
        Index("ix_chunks_doc_ordinal", "document_id", "ordinal"),
        Index("ix_chunks_scope", "company", "fiscal_year"),
    )

class ExtractionBase:
    """Columns every extracted datapoint carries.
    """

    id: Mapped[str] = mapped_column(String(64), primary_key=True)

    @declared_attr
    def document_id(cls) -> Mapped[str]:
        return mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)

    @declared_attr
    def chunk_id(cls) -> Mapped[str | None]:  
        return mapped_column(
            ForeignKey("chunks.id", ondelete="SET NULL"), nullable=True, index=True
        )

    @declared_attr
    def company(cls) -> Mapped[str]:  
        return mapped_column(String(256), index=True)

    @declared_attr
    def fiscal_year(cls) -> Mapped[int]:  
        return mapped_column(Integer, index=True)

    @declared_attr
    def page(cls) -> Mapped[int]:  
        return mapped_column(Integer, default=0)

    @declared_attr
    def bbox(cls) -> Mapped[list | None]:  
        return mapped_column(JSON, nullable=True)

    @declared_attr
    def quote(cls) -> Mapped[str]:  
        return mapped_column(Text, default="")

    @declared_attr
    def heading_path(cls) -> Mapped[list]:  
        return mapped_column(JSON, default=list)

    @declared_attr
    def confidence(cls) -> Mapped[str]:  
        return mapped_column(String(16), default="medium")

    @declared_attr
    def verified(cls) -> Mapped[bool]:  
        return mapped_column(Boolean, default=False)

    @declared_attr
    def created_at(cls) -> Mapped[datetime]:  
        return mapped_column(DateTime(timezone=True), default=utcnow)


class FteDatapoint(ExtractionBase, Base):
    """One disclosed employee-count figure.

    Annual reports disclose headcount several ways in the same document —
    year-end vs average, group vs segment, internal vs external. Rather than
    picking one and hiding the rest, every disclosed variant gets a row with it basis labelled.
    """

    __tablename__ = "fte_datapoints"

    value_verbatim: Mapped[str] = mapped_column(String(128))
    value_numeric: Mapped[float | None] = mapped_column(Float, nullable=True)
    measure: Mapped[str] = mapped_column(String(32), default="unknown", index=True)
    #: Which subset, when measure is sub_population.
    population_label: Mapped[str | None] = mapped_column(String(256), nullable=True)
    basis: Mapped[str] = mapped_column(String(32), default="unknown", index=True)
    scope: Mapped[str] = mapped_column(String(32), default="unknown", index=True)
    segment_label: Mapped[str | None] = mapped_column(String(256), nullable=True)
    employment_type: Mapped[str] = mapped_column(String(32), default="unknown")
    as_of_date: Mapped[str | None] = mapped_column(String(64), nullable=True)
    period_label: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, index=True)

    __table_args__ = (Index("ix_fte_scope", "company", "fiscal_year"),)


class SustainabilityTarget(ExtractionBase, Base):
    """One disclosed sustainability commitment.

    Structured *and* free text: the structured fields make targets comparable
    across companies and years, and `quote` keeps the original wording so a
    reader can check the structure did not distort the commitment.
    """

    __tablename__ = "sustainability_targets"

    metric: Mapped[str] = mapped_column(String(512))
    metric_category: Mapped[str] = mapped_column(String(32), default="other", index=True)
    target_value_verbatim: Mapped[str | None] = mapped_column(String(128), nullable=True)
    target_value_numeric: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str | None] = mapped_column(String(64), nullable=True)
    direction: Mapped[str] = mapped_column(String(32), default="reduce")
    baseline_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    baseline_value_verbatim: Mapped[str | None] = mapped_column(String(128), nullable=True)
    target_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    scope_boundary: Mapped[str | None] = mapped_column(String(512), nullable=True)
    status_verbatim: Mapped[str | None] = mapped_column(String(512), nullable=True)

    __table_args__ = (Index("ix_target_scope", "company", "fiscal_year"),)


class ChatSession(Base):
    """One conversation."""

    __tablename__ = "chat_sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(256), default="New conversation")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="ChatMessage.ordinal",
        lazy="selectin",
    )

    __table_args__ = (Index("ix_sessions_updated", "updated_at"),)


class ChatMessage(Base):
    """One row per turn, with the citations that were resolved for it.

    Citations are stored alongside the text rather than re-derived on read. History will show
    what the user was actually shown.
    """

    __tablename__ = "chat_messages"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("chat_sessions.id", ondelete="CASCADE"), index=True
    )
    #: Position within the conversation.
    ordinal: Mapped[int] = mapped_column(Integer)

    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    citations: Mapped[list] = mapped_column(JSON, default=list)
    unverified_numbers: Mapped[list] = mapped_column(JSON, default=list)
    scope: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    session: Mapped[ChatSession] = relationship(back_populates="messages")

    __table_args__ = (Index("ix_messages_session_ordinal", "session_id", "ordinal"),)
