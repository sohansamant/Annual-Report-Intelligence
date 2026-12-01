"""Turning retrieved passages into answers."""
from __future__ import annotations

import logging
import re
from collections.abc import AsyncIterator

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage

from app import observability
from app.models import getLLM
from app.rag.retriever import Passage, Retrieval
from app.schemas import ChatMessage

logger = logging.getLogger(__name__)

MAX_HISTORY_MESSAGES = 20

SYSTEM_PROMPT = """\
You answer questions about company annual reports, using only the passages you \
are given.

Rules:
- Answer ONLY from the numbered passages below. They are the complete extent of \
what you can see.
- Cite every fact with the marker of the passage it came from, written exactly \
as [^c1], [^c2]. Put the marker immediately after the claim it supports.
- Quote figures exactly as the report prints them — "128,000", not "128 thousand" \
or "about 128k". Do not convert units, restate in another currency, or round.
- Do not add, total, average or otherwise compute new figures. If a question \
needs arithmetic the report does not already show, say which figures you can see \
and that the calculation is not disclosed.
- If the passages do not contain the answer, say so plainly and state what they \
do cover. Do not answer from general knowledge about the company — you have no \
source for it, and a plausible invented figure is worse than no answer.
- If the passages disagree, or the same measure is disclosed on several bases \
(year-end vs average headcount, group vs segment), present each with its own \
citation rather than picking one.

Be concise. Use markdown for structure when it helps, and prefer a short table \
when comparing figures across years or segments.\
"""

NO_PASSAGES_PROMPT = """\
You answer questions about company annual reports.

No passages matched this question, so you have nothing to answer from.

Tell the user plainly that you could not find anything relevant in the ingested \
reports. If a scope was applied, mention it — the question may simply be outside \
the reports that are loaded. Suggest rephrasing, or widening the year or company \
filter. Do NOT answer from general knowledge, and never state a figure.\
"""

def format_passages(passages: list[Passage]) -> str:
    blocks: list[str] = []
    for index, passage in enumerate(passages, start=1):
        trail = " › ".join(passage.heading_path) if passage.heading_path else "—"
        blocks.append(
            f"[^c{index}] {passage.location}\n"
            f"Section: {trail}\n"
            f"{'Table' if passage.kind == 'table' else 'Text'}:\n"
            f"{passage.text}"
        )
    return "\n\n---\n\n".join(blocks)


def build_messages(
    retrieval: Retrieval, question: str, history: list[ChatMessage]
) -> list[BaseMessage]:
    """System prompt + recent turns + passages + the question."""
    if retrieval.is_empty:
        messages: list[BaseMessage] = [SystemMessage(content=NO_PASSAGES_PROMPT)]
    else:
        messages = [SystemMessage(content=SYSTEM_PROMPT)]

    for message in _recent(history, question):
        if message.role == "user":
            messages.append(HumanMessage(content=message.content))
        else:
            messages.append(AIMessage(content=strip_markers(message.content)))

    if retrieval.is_empty:
        scope = _describe_scope(retrieval)
        messages.append(
            HumanMessage(content=f"Question: {question}\n\nNo passages were retrieved.{scope}")
        )
    else:
        messages.append(
            HumanMessage(
                content=(
                    f"Passages:\n\n{format_passages(retrieval.passages)}\n\n"
                    f"---\n\nQuestion: {question}"
                )
            )
        )
    return messages

def _recent(history: list[ChatMessage], question: str) -> list[ChatMessage]:
    prior = [m for m in history if m.role in ("user", "assistant")]
    if prior and prior[-1].role == "user" and prior[-1].content == question:
        prior = prior[:-1]
    return prior[-MAX_HISTORY_MESSAGES:]

def _describe_scope(retrieval: Retrieval) -> str:
    parts: list[str] = []
    if retrieval.plan.companies:
        parts.append(f"companies {', '.join(retrieval.plan.companies)}")
    if retrieval.plan.fiscal_years:
        parts.append(f"years {', '.join(str(y) for y in retrieval.plan.fiscal_years)}")
    return f" The search was scoped to {' and '.join(parts)}." if parts else ""

#: The caret is optional when *reading* a marker, even though the prompt asks for
#: `[^cN]` and labels the passages the same way. A model that drops it — copying
#: some other convention it has seen — used to render as literal `[c2]` text in
#: the answer and count as zero citations here. Accepting both means a slip in
#: formatting degrades nothing.
_MARKER_RE = re.compile(r"\[\^?c(\d+)\]")

def strip_markers(text: str) -> str:
    return _MARKER_RE.sub("", text)

def cited_indices(text: str, passage_count: int) -> list[int]:
    seen: list[int] = []
    for match in _MARKER_RE.finditer(text):
        index = int(match.group(1)) - 1
        if 0 <= index < passage_count and index not in seen:
            seen.append(index)
    return seen

def _text_of(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
        return "".join(parts)
    return ""

async def stream_answer(
    retrieval: Retrieval, question: str, history: list[ChatMessage]
) -> AsyncIterator[str]:
    """Yield the answer incrementally."""
    model = getLLM()
    messages = build_messages(retrieval, question, history)

    async for chunk in model.astream(messages, **observability.callbacks()):
        text = _text_of(chunk.content)
        if text:
            yield text
