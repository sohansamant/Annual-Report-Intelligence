"""One chat turn, end to end.

    plan scope → retrieve passages → stream a cited answer
"""
from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

from app import observability
from app.rag import generator, planner, retriever, verifier
from app.schemas import ChatMessage, ChatScope, SourceRef, UnverifiedNumber

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class TurnResult:
    answer: str = ""
    citations: list[SourceRef] = field(default_factory=list)
    scope: ChatScope | None = None
    retrieved: int = 0
    reranked: bool = False
    #: Figures in the answer that the cited passages do not contain.
    unverified: list[UnverifiedNumber] = field(default_factory=list)
    #: Text of each passage the model saw, in marker order — `contexts[0]` is
    #: what `[^c1]` points at. Kept for verification and for evaluation.
    contexts: list[str] = field(default_factory=list)

# result is passed in rather than returned.

# The reason is a Python limitation. An async generator can only yield one kind of
# thing — here, pieces of text. But the caller needs two things: the text stream and
# the citations. You cannot return a second value from a generator.

# So the caller creates an empty TurnResult, passes it in, and the function fills it
# in as it goes. By the time the stream ends, the caller has both.

# An alternative would be yielding a mix of tokens and citation objects and having the
# caller sort them out, which is messier at every call site.
async def stream_turn(
    question: str,
    history: list[ChatMessage],
    ui_scope: ChatScope | None,
    result: TurnResult,
) -> AsyncIterator[str]:
    """Stream one answer, filling `result` as it goes."""
    with observability.span("chat_turn", input=question) as trace:
        plan = await planner.plan(question, ui_scope)
        retrieval = await retriever.retrieve(question, plan)

        result.scope = plan.as_chat_scope() if plan.is_scoped else None
        result.retrieved = len(retrieval.passages)
        result.reranked = retrieval.reranked

        result.citations = [p.as_source_ref() for p in retrieval.passages]
        result.contexts = [p.rerank_text for p in retrieval.passages]

        parts: list[str] = []
        async for text in generator.stream_answer(retrieval, question, history):
            parts.append(text)
            yield text

        result.answer = "".join(parts)
        result.unverified = verifier.verify_numbers(result.answer, result.contexts)

        cited = generator.cited_indices(result.answer, len(retrieval.passages))
        observability.update_current_trace(
            input=question,
            output=result.answer,
            metadata={
                "scope_companies": plan.companies,
                "scope_years": plan.fiscal_years,
                "scope_source": plan.source,
                "retrieved": len(retrieval.passages),
                "reranked": retrieval.reranked,
            },
        )
        trace.update(
            output=result.answer,
            retrieved=len(retrieval.passages),
            scope_source=plan.source,
            cited=len(cited),
            cited_passages=[retrieval.passages[i].location for i in cited],
            answer_chars=len(result.answer),
            unverified_numbers=[u.value for u in result.unverified],
        )
