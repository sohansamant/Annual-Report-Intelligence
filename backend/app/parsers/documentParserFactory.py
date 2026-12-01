"""Abstract Factory interface for PDF parsers.

Mirrors `app/models/`: one concrete factory per parser (Docling, LlamaParse…),
selected by `PARSER_PROVIDER`. Everything downstream — chunking, embedding,
extraction — consumes the normalised `ParsedDocument` below, so swapping the
parser never reaches past this package.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

class BlockKind(StrEnum):
    """Normalised block types.

    Deliberately small. Every parser must be able to produce these
    """

    HEADING = "heading"
    TEXT = "text"
    LIST_ITEM = "list_item"
    TABLE = "table"
    PICTURE = "picture"

@dataclass(frozen=True, slots=True)
class BBox:
    """Rectangle on a page, in PDF points with a **top-left** origin.

    Parsers normalise to top-left on the way out, so the rest of the system has one convention.
    """

    left: float
    top: float
    right: float
    bottom: float

    def as_list(self) -> list[float]:
        return [self.left, self.top, self.right, self.bottom]

@dataclass(slots=True)
class ParsedBlock:
    kind: BlockKind
    text: str
    page: int
    bbox: BBox | None = None
    #: Heading depth (1 = top level).
    level: int = 0
    #: Enclosing heading trail, outermost first, e.g. ["Governance Report", "Audit Committee"].
    heading_path: list[str] = field(default_factory=list)
    #: Table dimensions, when kind is TABLE.
    table_rows: int | None = None
    table_cols: int | None = None
    meta: dict = field(default_factory=dict)

    @property
    def is_table(self) -> bool:
        return self.kind is BlockKind.TABLE


@dataclass(slots=True)
class ParsedDocument:
    """Parser output, normalised across providers."""

    blocks: list[ParsedBlock]
    page_count: int
    parser: str
    #: Identifies the exact parser behaviour, so a change can invalidate the index.
    parser_version: str
    duration_seconds: float = 0.0
    meta: dict = field(default_factory=dict)

    @property
    def table_count(self) -> int:
        return sum(1 for b in self.blocks if b.is_table)

    @property
    def text_length(self) -> int:
        return sum(len(b.text) for b in self.blocks)

@dataclass(frozen=True, slots=True)
class ParserHealth:
    parser: str
    ready: bool
    detail: str = ""

class DocumentParserFactory(ABC):
    """Abstract Factory for creating document parsers."""

    #: Provider key, matched case-insensitively against PARSER_PROVIDER.
    name: str = "unknown"

    @abstractmethod
    def parse(self, pdf_path: Path, page_range: tuple[int, int] | None = None) -> ParsedDocument:
        """Parse a PDF into normalised blocks."""

    @abstractmethod
    def version(self) -> str:
        """Identifies parser + settings; changing it invalidates the index."""

    def health(self) -> ParserHealth:
        """Check the parser is usable before an ingestion run starts."""
        return ParserHealth(parser=self.name, ready=True)

class ParserNotAvailableError(RuntimeError):
    """Raised when the configured parser has no implementation yet."""
