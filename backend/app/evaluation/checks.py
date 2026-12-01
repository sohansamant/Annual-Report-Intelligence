"""Deterministic answer checks — no judge model, so they are free and repeatable.

They complement the RAGAS scores, which are LLM-judged and therefore noisy:
a check here either passes or it does not, run after run.
"""
from __future__ import annotations

import re

from app.rag.generator import cited_indices
from app.rag.verifier import extract_figures, interpretations

#: Phrases a model uses when it correctly declines to answer.
_REFUSAL_RE = re.compile(
    r"(not (?:been )?(?:disclosed|available|included|reported|provided|mentioned|found|contain)"
    r"|no (?:information|data|passages?|figures?)"
    r"|(?:could|can)(?:not|n't| not) (?:find|answer|determine|locate)"
    r"|does not (?:contain|include|cover|disclose|provide)"
    r"|do not (?:contain|include|cover|disclose|provide))",
    re.IGNORECASE,
)


def figure_recall(answer: str, expected: list[list[str]]) -> float | None:
    """Share of expected figures that appear in the answer.

    Each entry in `expected` is a list of acceptable spellings of one figure
    (e.g. ["2,252", "2.3"] for EUR 2,252 million / 2.3 billion). Matching uses
    the same normalisation as the verifier, so "15.4" matches "15,4%".
    """
    if not expected:
        return None
    printed = set()
    for figure in extract_figures(answer, skip_trivial=False):
        printed |= figure.values

    hits = 0
    for alternatives in expected:
        wanted = set().union(*(interpretations(a) for a in alternatives))
        if wanted & printed:
            hits += 1
    return hits / len(expected)


def has_citation(answer: str, passage_count: int) -> bool:
    return bool(cited_indices(answer, passage_count))


def is_refusal(answer: str) -> bool:
    return bool(_REFUSAL_RE.search(answer))
