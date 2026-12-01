"""Docling parser — local, CPU/MPS, no data leaves the machine.

Figures and infographics are explicitly out of scope
"""
from __future__ import annotations

import logging
import time
from functools import cached_property
from pathlib import Path

from app.core.config import get_settings
from app.parsers.documentParserFactory import (
    BBox,
    BlockKind,
    DocumentParserFactory,
    ParsedBlock,
    ParsedDocument,
    ParserHealth,
)

logger = logging.getLogger(__name__)

# Change this when parsing behaviour changes in a way that should invalidate an
# existing index (different options, different Docling major version).
_BEHAVIOUR_VERSION = "1"

class DoclingParser(DocumentParserFactory):
    """Concrete factory for Docling-based parsing."""

    name = "docling"

    @cached_property
    def _converter(self):
        """Built once and reused.

        Model load and torch warm-up dominate the first call (~13s/page falling to ~2.7s/page once warm)
        """
        from docling.datamodel import vlm_model_specs
        from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption

        settings = get_settings()

        options = PdfPipelineOptions()
        # Text-layer PDFs only. OCR roughly triples parse time
        options.do_ocr = settings.docling_do_ocr
        options.do_table_structure = True
        options.table_structure_options.do_cell_matching = True

        options.do_picture_classification = False
        options.do_picture_description = False
        options.do_code_enrichment = False
        options.do_formula_enrichment = False
        options.generate_page_images = False
        options.generate_picture_images = False

        device = {
            "auto": AcceleratorDevice.AUTO,
            "cpu": AcceleratorDevice.CPU,
            "mps": AcceleratorDevice.MPS,
            "cuda": AcceleratorDevice.CUDA,
        }[settings.docling_device]
        options.accelerator_options = AcceleratorOptions(device=device)

        logger.info("Building Docling converter (device=%s, ocr=%s)", device, options.do_ocr)
        return DocumentConverter(
            format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
        )

    def version(self) -> str:
        settings = get_settings()
        try:
            import docling

            lib = getattr(docling, "__version__", "unknown")
        except Exception:
            lib = "unknown"
        return f"docling-{lib}-v{_BEHAVIOUR_VERSION}-ocr{int(settings.docling_do_ocr)}"

    def parse(self, pdf_path: Path, page_range: tuple[int, int] | None = None) -> ParsedDocument:
        from docling_core.types.doc import (
            ListItem,
            SectionHeaderItem,
            TableItem,
            TextItem,
        )

        started = time.perf_counter()
        kwargs = {"page_range": page_range} if page_range else {}
        result = self._converter.convert(str(pdf_path), **kwargs)
        doc = result.document

        blocks: list[ParsedBlock] = []
        # Heading trail by depth, so every block knows which section it sits in.
        # That context "12,140" is meaningless  without "Offshore Wind segment headcount" above it.
        heading_stack: dict[int, str] = {}

        for item, level in doc.iterate_items():

            page, bbox = _provenance(item, doc)
            if page is None:
                continue  # no provenance means we cannot cite it; skip

            if isinstance(item, SectionHeaderItem):
                heading_stack[level] = item.text

                for depth in list(heading_stack):
                    if depth > level:
                        del heading_stack[depth]
                blocks.append(
                    ParsedBlock(
                        kind=BlockKind.HEADING,
                        text=item.text,
                        page=page,
                        bbox=bbox,
                        level=level,
                        heading_path=_path(heading_stack, level),
                    )
                )

            elif isinstance(item, TableItem):
                markdown = item.export_to_markdown(doc)
                if not markdown.strip():
                    continue
                blocks.append(
                    ParsedBlock(
                        kind=BlockKind.TABLE,
                        text=markdown,
                        page=page,
                        bbox=bbox,
                        heading_path=_path(heading_stack),
                        table_rows=item.data.num_rows,
                        table_cols=item.data.num_cols,
                    )
                )

            elif isinstance(item, ListItem):
                if item.text.strip():
                    blocks.append(
                        ParsedBlock(
                            kind=BlockKind.LIST_ITEM,
                            text=item.text,
                            page=page,
                            bbox=bbox,
                            heading_path=_path(heading_stack),
                        )
                    )

            elif isinstance(item, TextItem):
                if item.text.strip():
                    blocks.append(
                        ParsedBlock(
                            kind=BlockKind.TEXT,
                            text=item.text,
                            page=page,
                            bbox=bbox,
                            heading_path=_path(heading_stack),
                        )
                    )
            # PictureItem intentionally dropped — figures are out of scope.

        duration = time.perf_counter() - started
        page_count = doc.num_pages()

        logger.info(
            "Docling parsed %s: %d pages, %d blocks, %d tables in %.1fs (%.2fs/page)",
            pdf_path.name,
            page_count,
            len(blocks),
            sum(1 for b in blocks if b.is_table),
            duration,
            duration / max(page_count, 1),
        )

        return ParsedDocument(
            blocks=blocks,
            page_count=page_count,
            parser=self.name,
            parser_version=self.version(),
            duration_seconds=duration,
            meta={"page_range": list(page_range) if page_range else None},
        )

    def health(self) -> ParserHealth:
        try:
            import docling
            import docling_core
        except ImportError as exc:
            return ParserHealth(
                parser=self.name,
                ready=False,
                detail=f"Docling is not installed ({exc}). Run `uv sync`.",
            )
        return ParserHealth(parser=self.name, ready=True, detail=self.version())

def _provenance(item, doc) -> tuple[int | None, BBox | None]:
    """Page number and top-left-origin bbox for a Docling item."""
    prov = getattr(item, "prov", None)
    if not prov:
        return None, None

    first = prov[0]
    page_no = first.page_no
    raw = getattr(first, "bbox", None)
    if raw is None:
        return page_no, None

    try:
        page = doc.pages.get(page_no)
        height = page.size.height if page else None
        box = raw.to_top_left_origin(page_height=height) if height else raw
    except Exception:
        box = raw

    return page_no, BBox(left=box.l, top=box.t, right=box.r, bottom=box.b)


def _path(heading_stack: dict[int, str], below_level: int | None = None) -> list[str]:
    depths = sorted(d for d in heading_stack if below_level is None or d < below_level)
    return [heading_stack[d] for d in depths]
