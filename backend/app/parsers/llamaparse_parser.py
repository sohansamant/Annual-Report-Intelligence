"""LlamaParse parser — placeholder."""
from __future__ import annotations

from pathlib import Path

from app.parsers.documentParserFactory import (
    DocumentParserFactory,
    ParsedDocument,
    ParserHealth,
)

class LlamaParseParser(DocumentParserFactory):
    name = "llamaparse"

    def version(self) -> str:
        return "llamaparse-unimplemented"

    def parse(self, pdf_path: Path, page_range: tuple[int, int] | None = None) -> ParsedDocument:
        raise NotImplementedError(
            "LlamaParse is not implemented yet. Set PARSER_PROVIDER=docling."
        )

    def health(self) -> ParserHealth:
        return ParserHealth(
            parser=self.name,
            ready=False,
            detail="LlamaParse is declared but not implemented yet.",
        )
