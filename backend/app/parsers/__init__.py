"""Document parsing layer.

Import from here rather than from a parser module directly:

    from app.parsers import get_parser
"""

from app.parsers.documentParserFactory import (
    BBox,
    BlockKind,
    DocumentParserFactory,
    ParsedBlock,
    ParsedDocument,
    ParserHealth,
    ParserNotAvailableError,
)
from app.parsers.manager import (
    PARSER_REGISTRY,
    PLANNED_PARSERS,
    ParserManager,
    get_parser,
    probe_parser,
)

__all__ = [
    "PARSER_REGISTRY",
    "PLANNED_PARSERS",
    "BBox",
    "BlockKind",
    "DocumentParserFactory",
    "ParsedBlock",
    "ParsedDocument",
    "ParserHealth",
    "ParserManager",
    "ParserNotAvailableError",
    "get_parser",
    "probe_parser",
]
