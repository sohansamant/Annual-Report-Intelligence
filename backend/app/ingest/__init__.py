"""Document ingestion: parse → chunk → embed → index → extract.

Only the chunker is re-exported here. `pipeline` deliberately is not: it depends on `app.extract`, which in turn reads the chunker and the vector store, and re-exporting it would make importing *anything* from this package pull the extractor in behind it — a cycle. Import the orchestrator explicitly:

    from app.ingest.pipeline import ingest_pdf
"""

from app.ingest.chunker import Chunk, chunk_document, chunk_id_for, page_for_offset

__all__ = [
    "Chunk",
    "chunk_document",
    "chunk_id_for",
    "page_for_offset",
]
