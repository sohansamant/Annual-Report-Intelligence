"""ParserManager — the single place a parser is chosen."""
from __future__ import annotations
import logging

from app.core.config import get_settings
from app.parsers.docling_parser import DoclingParser
from app.parsers.documentParserFactory import (
    DocumentParserFactory,
    ParserHealth,
    ParserNotAvailableError,
)
from app.parsers.llamaparse_parser import LlamaParseParser

logger = logging.getLogger(__name__)

PARSER_REGISTRY: dict[str, type[DocumentParserFactory]] = {
    "DOCLING": DoclingParser,
}

PLANNED_PARSERS: dict[str, type[DocumentParserFactory]] = {
    "LLAMAPARSE": LlamaParseParser,
}

class ParserManager:
    """Singleton holding the configured parser."""

    _instance: ParserManager | None = None

    def __new__(cls) -> ParserManager:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self) -> None:
        if getattr(self, "_initialized", False):
            return

        key = get_settings().parser_provider.upper()
        parser_class = PARSER_REGISTRY.get(key)

        if parser_class is None:
            available = ", ".join(sorted(p.lower() for p in PARSER_REGISTRY))
            if key in PLANNED_PARSERS:
                raise ParserNotAvailableError(
                    f"PARSER_PROVIDER={key.lower()!r} is declared but not implemented yet. "
                    f"Set PARSER_PROVIDER to one of: {available}."
                )
            raise ParserNotAvailableError(
                f"Unknown PARSER_PROVIDER={key.lower()!r}. Available: {available}. "
                f"Planned: {', '.join(sorted(p.lower() for p in PLANNED_PARSERS))}."
            )

        logger.info("Initializing ParserManager with parser: %s", key)
        self.parser: DocumentParserFactory = parser_class()
        self._initialized = True

    def get_parser(self) -> DocumentParserFactory:
        return self.parser

    def health(self) -> ParserHealth:
        return self.parser.health()

    @classmethod
    def reset(cls) -> None:
        """Test hook — drop the singleton so settings changes take effect."""
        cls._instance = None


def get_parser() -> DocumentParserFactory:
    """The configured parser."""
    return ParserManager().get_parser()


def probe_parser() -> ParserHealth:
    """Check the configured parser without parsing anything."""
    settings = get_settings()
    try:
        return ParserManager().health()
    except ParserNotAvailableError as exc:
        return ParserHealth(parser=settings.parser_provider, ready=False, detail=str(exc))
