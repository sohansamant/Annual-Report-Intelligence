"""Choosing which chunks to run the extractor over.

Two searches, unioned:

* **Lexical** — the vocabulary of these disclosures is narrow and stable
  ("full-time equivalent", "net zero", "baseline"). Cheap, high precision, and
  it never misses an exact phrase the way an embedding can.
* **Vector** — catches the phrasings the keyword list does not anticipate, and
  it is the channel that keeps working when a report words things unusually.

We need both methods as neither one is best.
"""
from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass

from app.db import Chunk as ChunkRow
from app.ingest import vectorstore
from app.models import loadEmbeddingModel

logger = logging.getLogger(__name__)

@dataclass(frozen=True, slots=True)
class Candidate:
    chunk: ChunkRow
    score: float
    reason: str

# --------------------------------------------------------------------------
# Lexical
# --------------------------------------------------------------------------

#: (pattern, weight). Weights are coarse on purpose
FTE_PATTERNS: list[tuple[re.Pattern[str], float]] = [
    (re.compile(r"\bfull[- ]time equivalent", re.I), 3.0),
    (re.compile(r"\bfull[-FTE]time equivalent", re.I), 3.0),
    (re.compile(r"\bFTEs?\b"), 3.0),
    (re.compile(r"\b(?:average |total )?number of employees\b", re.I), 3.0),
    (re.compile(r"\bemployees? at (?:the )?year[- ]end\b", re.I), 2.5),
    (re.compile(r"\bheadcount\b", re.I), 2.0),
    (re.compile(r"\bpermanent (?:and temporary )?employees\b", re.I), 1.5),
    (re.compile(r"\bworkforce\b", re.I), 1.0),
    (re.compile(r"\bemploye(?:es|d|ment)\b", re.I), 0.5),
    (re.compile(r"\bpeople\b", re.I), 0.3),
]

SUSTAINABILITY_PATTERNS: list[tuple[re.Pattern[str], float]] = [
    (re.compile(r"\bnet[- ]zero\b", re.I), 3.0),
    (re.compile(r"\bscope [123]\b", re.I), 3.0),
    (re.compile(r"\bscience[- ]based target|SBTi\b", re.I), 3.0),
    (re.compile(r"\bby 20[2-5]\d\b"), 2.0),
    (re.compile(r"\btargets?\b", re.I), 1.5),
    (re.compile(r"\bbaseline\b", re.I), 1.5),
    (re.compile(r"\bgreenhouse gas|GHG|tCO2e?|CO2e\b", re.I), 2.0),
    (re.compile(r"\bemissions?\b", re.I), 1.5),
    (re.compile(r"\brenewable|deforestation|circular|recycl", re.I), 1.0),
    (re.compile(r"\bwater|waste|packaging|plastic\b", re.I), 0.8),
    (re.compile(r"\bgender balance|diversity|women in management\b", re.I), 1.0),
    (re.compile(r"\bcommit(?:ment|ted|s)?\b", re.I), 0.5),
]

_HAS_NUMBER = re.compile(r"\d")

MIN_LEXICAL_SCORE = 3.0

FTE_PROBES = [
    "total number of employees at the end of the year",
    "average number of full-time equivalent employees during the year",
    "employees by geographic region and business segment",
    "our workforce headcount and contractors",
]

SUSTAINABILITY_PROBES = [
    "our target to reduce greenhouse gas emissions by a target year against a baseline",
    "commitment to reach net zero emissions across the value chain",
    "targets for renewable energy, water use, waste and packaging",
    "diversity and gender representation targets",
]

def lexical_score(text: str, patterns: list[tuple[re.Pattern[str], float]]) -> float:
    """Sum of weights for patterns present, counted once each.

    Once each, not once per occurrence.
    """
    return sum(weight for pattern, weight in patterns if pattern.search(text))

def select_lexical(
    chunks: list[ChunkRow],
    patterns: list[tuple[re.Pattern[str], float]],
    *,
    require_number: bool,
) -> dict[str, Candidate]:
    found: dict[str, Candidate] = {}
    for chunk in chunks:
        if require_number and not _HAS_NUMBER.search(chunk.text):
            continue
        haystack = " › ".join(chunk.heading_path or []) + "\n" + chunk.text
        score = lexical_score(haystack, patterns)
        if score >= MIN_LEXICAL_SCORE:
            found[chunk.id] = Candidate(chunk=chunk, score=score, reason="lexical")
    return found


async def select_vector(
    chunks: list[ChunkRow],
    probes: list[str],
    *,
    document_id: str,
    per_probe: int,
) -> dict[str, Candidate]:
    """Top chunks for each probe query, scoped to this document.
    """
    by_id = {chunk.id: chunk for chunk in chunks}
    found: dict[str, Candidate] = {}
    try:
        embedder = loadEmbeddingModel()
        vectors = await asyncio.gather(*(embedder.aembed_query(p) for p in probes))
        for vector in vectors:
            for point in await vectorstore.search(
                vector, limit=per_probe, document_id=document_id
            ):
                chunk = by_id.get(str(point.id))
                if chunk is None:
                    continue
                # Cosine similarity is 0..1; scale it into the lexical range so
                # the two channels can share one ordering.
                score = float(point.score) * 4.0
                existing = found.get(chunk.id)
                if existing is None or score > existing.score:
                    found[chunk.id] = Candidate(chunk=chunk, score=score, reason="vector")
    except Exception as exc:
        logger.warning("Vector candidate selection unavailable (%s); using lexical only", exc)
    return found


async def select_candidates(
    chunks: list[ChunkRow],
    *,
    kind: str,
    document_id: str,
    limit: int,
    vector_per_probe: int = 8,
) -> list[Candidate]:
    """Ranked candidate chunks for one extraction kind."""

    if kind == "fte":
        patterns, probes, require_number = FTE_PATTERNS, FTE_PROBES, True
    elif kind == "sustainability":
        patterns, probes, require_number = SUSTAINABILITY_PATTERNS, SUSTAINABILITY_PROBES, False
    else:
        raise ValueError(f"Unknown extraction kind {kind!r}")

    # Search1: Lexical search
    merged = select_lexical(chunks, patterns, require_number=require_number)

    # Search2: Vector Search
    for chunk_id, candidate in (
        await select_vector(chunks, probes, document_id=document_id, per_probe=vector_per_probe)
    ).items():
        existing = merged.get(chunk_id)
        if existing is None:
            merged[chunk_id] = candidate
        else:
            # Rank Chunks found by both method 
            merged[chunk_id] = Candidate(
                chunk=existing.chunk,
                score=existing.score + candidate.score,
                reason="lexical+vector",
            )

    ranked = sorted(merged.values(), key=lambda c: (-c.score, c.chunk.ordinal))
    logger.info(
        "%s candidates for %s: %d chunks scored, %d selected (of %d)",
        kind,
        document_id,
        len(merged),
        min(limit, len(ranked)),
        len(chunks),
    )
    return ranked[:limit]
