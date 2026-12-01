"""Retrieval-augmented answering. 
    question --> planner --> retriever (search + rerank) --> generator
"""

from app.rag.generator import (
    build_messages,
    cited_indices,
    format_passages,
    stream_answer,
)
from app.rag.planner import Corpus, QueryPlan, companies_in, load_corpus, plan, years_in
from app.rag.retriever import Passage, Retrieval, retrieve
from app.rag.verifier import verify_numbers

__all__ = [
    "Corpus",
    "Passage",
    "QueryPlan",
    "Retrieval",
    "build_messages",
    "cited_indices",
    "companies_in",
    "format_passages",
    "load_corpus",
    "plan",
    "retrieve",
    "stream_answer",
    "verify_numbers",
    "years_in",
]
