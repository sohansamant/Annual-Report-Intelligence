"""Running the model over a candidate chunk and keeping only what looks correct."""
from __future__ import annotations
import json
import logging
import re
from dataclasses import dataclass, field
from typing import TypeVar

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, ValidationError

from app.extract.prompts import build_user_prompt
from app.extract.validator import (
    figure_within,
    locate,
    looks_like_a_figure,
    value_supported_by,
)
from app.ingest.chunker import page_for_offset

logger = logging.getLogger(__name__)

TModel = TypeVar("TModel", bound=BaseModel)

_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)

@dataclass(slots=True)
class ValidatedFinding:
    payload: BaseModel
    quote: str
    page: int
    offset: int

@dataclass(slots=True)
class ChunkExtraction:
    findings: list[ValidatedFinding] = field(default_factory=list)
    rejected: dict[str, int] = field(default_factory=dict)

    def reject(self, reason: str) -> None:
        self.rejected[reason] = self.rejected.get(reason, 0) + 1

def _extract_json(raw: str) -> dict | None:
    """Best-effort JSON object out of a model's reply."""
    text = raw.strip()
    fenced = _FENCE.search(text)
    if fenced:
        text = fenced.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        parsed = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


async def call_model(llm: BaseChatModel, schema: type[TModel], system: str, user: str) -> TModel:
    messages = [SystemMessage(content=system), HumanMessage(content=user)]
    try:
        structured = llm.with_structured_output(schema)
        result = await structured.ainvoke(messages)
        if isinstance(result, schema):
            return result
        if isinstance(result, dict):
            return schema.model_validate(result)
    except Exception as exc:
        logger.debug("Structured output unavailable (%s); parsing text instead", exc)

    reply = await llm.ainvoke(
        [
            SystemMessage(content=system + "\n\nRespond with JSON only, no commentary."),
            HumanMessage(content=user),
        ]
    )
    content = reply.content if isinstance(reply.content, str) else str(reply.content)
    payload = _extract_json(content)
    if payload is None:
        logger.warning("Extractor returned unparseable output: %.200s", content)
        return schema()
    try:
        return schema.model_validate(payload)
    except ValidationError as exc:
        logger.warning("Extractor output failed schema validation: %s", exc)
        return schema()

async def extract_from_chunk(
    llm: BaseChatModel,
    *,
    chunk,
    system: str,
    schema: type[TModel],
    value_field: str | None,
    optional_value_fields: tuple[str, ...] = (),
) -> ChunkExtraction:
    """Findings from one chunk, validated.

    `value_field` names the field whose figure the finding cannot exist without:
    if it is missing, malformed or absent from the quote, the finding goes.
    `None` means there is no such field — a qualitative target like "net zero
    across our value chain" is a real disclosure and must not be dropped for
    lacking a digit.

    `optional_value_fields` are figures a finding may or may not carry. These
    are cleared rather than fatal: a target whose baseline the model garbled is
    still a target, and blanking one field loses less than dropping the row.
    """
    outcome = ChunkExtraction()
    user = build_user_prompt(
        heading_path=chunk.heading_path or [],
        page=chunk.page_start,
        text=chunk.text,
    )

    result = await call_model(llm, schema, system, user)

    seen: set[str] = set()

    for finding in getattr(result, "findings", []):
        quote = (getattr(finding, "quote", "") or "").strip()

        located = locate(quote, chunk.text)
        if located is None:
            outcome.reject("quote_not_in_source")
            logger.debug("Rejected finding, quote not in chunk %s: %.120s", chunk.id, quote)
            continue

        if value_field is not None:
            value = (getattr(finding, value_field, "") or "").strip()
            if not value:
                outcome.reject("empty_value")
                continue
            if not looks_like_a_figure(value):
                salvaged = figure_within(value, quote)
                if salvaged is None:
                    outcome.reject("value_not_a_figure")
                    continue
                logger.debug("Salvaged %r from %.80r", salvaged, value)
                setattr(finding, value_field, salvaged)
                value = salvaged
                outcome.reject("value_salvaged")
            if not value_supported_by(value, quote):
                outcome.reject("value_not_in_quote")
                continue

        for optional in optional_value_fields:
            claimed = (getattr(finding, optional, None) or "").strip()
            if not claimed:
                continue
            if not looks_like_a_figure(claimed) or not value_supported_by(claimed, quote):
                setattr(finding, optional, None)
                outcome.reject("value_dropped")

        verbatim = chunk.text[located.offset : located.offset + located.length]
        key = _dedupe_key(finding, verbatim)
        if key in seen:
            outcome.reject("duplicate")
            continue
        seen.add(key)

        outcome.findings.append(
            ValidatedFinding(
                payload=finding,
                quote=verbatim,
                page=page_for_offset(chunk.page_map, located.offset, chunk.page_start),
                offset=located.offset,
            )
        )
    return outcome


def _dedupe_key(finding: BaseModel, quote: str) -> str:
    """Identity of a finding for within-chunk deduplication.
    """
    parts = [quote]
    for name in (
        "value_verbatim",
        "basis",
        "scope",
        "segment_label",
        "employment_type",
        "metric",
        "target_year",
        "target_value_verbatim",
    ):
        if hasattr(finding, name):
            parts.append(str(getattr(finding, name)))
    return "|".join(parts).lower()
