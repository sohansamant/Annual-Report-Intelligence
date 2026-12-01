"""Structure-aware chunking.

Docling hands us a document *tree* — headings with depth, tables with cell
structure, and a page number on every block.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from app.core.config import get_settings
from app.parsers import BlockKind, ParsedBlock, ParsedDocument

#: Stable namespace for deterministic chunk IDs. Must never change — it is what
#: makes re-ingestion upsert over the same rows instead of duplicating them.
CHUNK_NAMESPACE = uuid.UUID("6f0d1f9c-6a1f-4a3e-9c1a-2b7d5e8f0a11")

#: Separator between blocks packed into one chunk. Its length is part of the
#: page-offset arithmetic below, so it lives in a constant rather than inline.
BLOCK_SEP = "\n\n"

@dataclass(slots=True)
class Chunk:
    ordinal: int
    kind: str
    text: str
    embed_text: str
    page_start: int
    page_end: int
    bbox: list[float] | None
    heading_path: list[str] = field(default_factory=list)
    table_rows: int | None = None
    table_cols: int | None = None
    page_map: list[list[int]] = field(default_factory=list)

    @property
    def char_count(self) -> int:
        return len(self.text)

def chunk_id_for(content_sha256: str, pipeline_version: str, ordinal: int) -> str:
    """Deterministic chunk ID.

    Derived from content + pipeline version + position, so re-running ingestion
    produces identical IDs and both Postgres and Qdrant upsert in place.
    Bumping the pipeline version yields a fresh ID space, which is how a
    re-index cleanly replaces the old vectors.
    """
    return str(uuid.uuid5(CHUNK_NAMESPACE, f"{content_sha256}:{pipeline_version}:{ordinal}"))

def page_for_offset(page_map: list[list[int]] | None, offset: int, default: int) -> int:
    if not page_map:
        return default
    page = page_map[0][1]
    for start, candidate in page_map:
        if start > offset:
            break
        page = candidate
    return page

def build_embed_text(text: str, heading_path: list[str], kind: str) -> str:
    """Prepend section context to the text that gets embedded.
    """
    parts: list[str] = []
    if heading_path:
        parts.append(" › ".join(heading_path))
    if kind == BlockKind.TABLE:
        parts.append("[table]")
    parts.append(text)
    return "\n".join(parts)

def chunk_document(parsed: ParsedDocument) -> list[Chunk]:
    settings = get_settings()
    target = settings.chunk_target_chars
    overlap = settings.chunk_overlap_chars
    ceiling = settings.max_chunk_chars

    chunks: list[Chunk] = []
    buffer: list[ParsedBlock] = []
    buffer_chars = 0

    def flush() -> None:
        nonlocal buffer, buffer_chars
        if not buffer:
            return

        pieces: list[str] = []
        page_map: list[list[int]] = []
        cursor = 0
        for block in buffer:
            if pieces:
                cursor += len(BLOCK_SEP)
            if not page_map or page_map[-1][1] != block.page:
                page_map.append([cursor, block.page])
            pieces.append(block.text)
            cursor += len(block.text)

        text = BLOCK_SEP.join(pieces)
        # Leading whitespace would shift every offset in the page map, so trim  only the trailing end.
        text = text.rstrip()
        if text:
            heading_path = buffer[0].heading_path
            chunks.append(
                Chunk(
                    ordinal=len(chunks),
                    kind="text",
                    text=text,
                    embed_text=build_embed_text(text, heading_path, "text"),
                    page_start=min(b.page for b in buffer),
                    page_end=max(b.page for b in buffer),
                    bbox=buffer[0].bbox.as_list() if buffer[0].bbox else None,
                    heading_path=heading_path,
                    page_map=page_map,
                )
            )
        buffer = []
        buffer_chars = 0

    for block in parsed.blocks:

        if block.kind is BlockKind.TABLE:
            # Tables interrupt the prose buffer and stand alone.
            flush()

            for part in split_table(block.text, ceiling):

                chunks.append(
                    Chunk(
                        ordinal=len(chunks),
                        kind="table",
                        text=part,
                        embed_text=build_embed_text(part, block.heading_path, BlockKind.TABLE),
                        page_start=block.page,
                        page_end=block.page,
                        bbox=block.bbox.as_list() if block.bbox else None,
                        heading_path=block.heading_path,
                        table_rows=block.table_rows,
                        table_cols=block.table_cols,
                        page_map=[[0, block.page]],
                    )
                )
            continue

        if block.kind is BlockKind.HEADING:
            flush()
            buffer.append(block)
            buffer_chars += len(block.text)
            continue

        if buffer_chars + len(block.text) > target and buffer:
            tail = _overlap_tail(buffer, overlap)
            flush()
            buffer = list(tail)
            buffer_chars = sum(len(b.text) for b in buffer)

        buffer.append(block)
        buffer_chars += len(block.text)

    flush()
    return chunks

def split_table(markdown: str, ceiling: int) -> list[str]:
    """Split an oversized markdown table by rows, repeating its header.

    The ceiling is a character budget standing in for the embedding model's
    token window. Financial tables are digit- and punctuation-dense, roughly two
    characters per token against prose's four, so the budget is deliberately
    conservative rather than tuned to prose.
    """
    if len(markdown) <= ceiling:
        return [markdown]

    lines = markdown.splitlines()
    # A markdown table's first two lines are the header row and the alignment
    # separator. Without them there is nothing to repeat, so fall back to a
    # plain line-wise split.
    header: list[str] = []
    body = lines
    if len(lines) >= 2 and lines[0].lstrip().startswith("|") and set(lines[1]) <= set("|-: "):
        header = lines[:2]
        body = lines[2:]

    header_text = "\n".join(header)
    header_cost = len(header_text) + 1 if header else 0 # since header will be repeated on each table part
    budget = ceiling - header_cost - 40  # 40 leaves room for the part marker

    parts: list[str] = []
    current: list[str] = []
    size = 0
    for line in body:
        # A single row wider than the budget still has to go somewhere; emitting
        # it alone is better than dropping it.
        if current and size + len(line) + 1 > budget:
            parts.append(current)
            current, size = [], 0
        current.append(line)
        size += len(line) + 1
    if current:
        parts.append(current)

    total = len(parts)
    out: list[str] = []
    for index, rows in enumerate(parts, start=1):
        marker = f"\n\n[table continued — part {index} of {total}]" if total > 1 else ""
        chunk = "\n".join(([header_text] if header else []) + rows) + marker
        out.append(chunk)
    return out


def _overlap_tail(buffer: list[ParsedBlock], overlap_chars: int) -> list[ParsedBlock]:
    """Trailing blocks to carry into the next chunk.

    Whole blocks rather than a character slice, so the overlap never begins
    mid-sentence.
    """
    if overlap_chars <= 0:
        return []
    tail: list[ParsedBlock] = []
    total = 0
    for block in reversed(buffer):
        if total >= overlap_chars:
            break
        # Repeating a heading into the next chunk adds noise.
        if block.kind is BlockKind.HEADING:
            continue
        tail.insert(0, block)
        total += len(block.text)
    return tail
