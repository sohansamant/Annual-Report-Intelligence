from __future__ import annotations
from datetime import UTC, datetime

import pytest

from app.rag.generator import (
    build_messages,
    format_passages
)
from app.rag.planner import QueryPlan, companies_in, years_in
from app.rag.retriever import Passage, Retrieval
from app.schemas import ChatMessage, ChatScope

CORPUS_COMPANIES = ["ABN AMRO Bank", "Unilever"]
CORPUS_YEARS = [2024, 2025]

def _passage(index: int = 1, **kwargs) -> Passage:
    defaults = dict(
        chunk_id=f"chunk-{index}",
        document_id="doc-1",
        company="ABN AMRO Bank",
        fiscal_year=2025,
        page_start=42,
        page_end=42,
        kind="text",
        heading_path=["Our People"],
        text=f"Passage {index} text.",
        score=0.9,
    )
    defaults.update(kwargs)
    return Passage(**defaults)

def _message(role: str, content: str) -> ChatMessage:
    return ChatMessage(
        id=f"msg-{role}",
        session_id="sess-1",
        role=role,
        content=content,
        created_at=datetime.now(UTC),
    )

@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("how many staff in 2024?", [2024]),
        ("compare FTE from 2024 to 2025", [2024, 2025]),
        ("what about FY2025", [2025]),
        ("employees in Report_2025", [2025]),  # '_' must not defeat the match
        ("how many employees?", []),
    ],
)
def test_years_are_read_out_of_the_question(question, expected):
    assert years_in(question, CORPUS_YEARS) == expected

def test_a_company_is_matched_on_its_distinctive_tokens():
    """The user writes 'ABN AMRO'; the index holds 'ABN AMRO Bank'."""
    assert companies_in("how many staff at ABN AMRO?", CORPUS_COMPANIES) == ["ABN AMRO Bank"]

def test_company_matching_is_case_insensitive():
    assert companies_in("abn amro headcount", CORPUS_COMPANIES) == ["ABN AMRO Bank"]

def test_a_weak_token_alone_does_not_match_a_company():
    """'bank' appears in the stored name but identifies nothing."""
    assert companies_in("what does the bank disclose?", CORPUS_COMPANIES) == []

def test_an_unknown_company_leaves_the_scope_open():
    """Better to search everything than to scope to something not indexed."""
    assert companies_in("how many staff at Shell?", CORPUS_COMPANIES) == []

def test_two_companies_can_be_scoped_at_once():
    assert companies_in("compare ABN AMRO and Unilever", CORPUS_COMPANIES) == [
        "ABN AMRO Bank",
        "Unilever",
    ]

def test_plan_reports_whether_it_is_scoped():
    assert QueryPlan().is_scoped is False
    assert QueryPlan(fiscal_years=[2025]).is_scoped is True
    assert QueryPlan(companies=["Unilever"]).as_chat_scope() == ChatScope(companies=["Unilever"])


# --------------------------------------------------------------------------
# The citation contract
# --------------------------------------------------------------------------
def test_passages_are_numbered_from_one_to_match_the_markers():
    """[^c1] must mean the first passage — the UI indexes on it.

    The label has to be the marker the model is asked to write, character for
    character. Labelling a passage `[c1]` while asking for `[^c1]` had the model
    copying the label it could see instead of the rule it was told, and the
    answer rendered `[c2]` as literal text.
    """
    rendered = format_passages([_passage(1), _passage(2)])
    assert "[^c1]" in rendered
    assert "[^c2]" in rendered
    assert "[^c0]" not in rendered

def test_a_passage_carries_its_location_and_section():
    rendered = format_passages([_passage(1, page_start=42, page_end=42)])
    assert "ABN AMRO Bank FY2025, p. 42" in rendered
    assert "Our People" in rendered

def test_a_multi_page_passage_shows_the_range():
    assert _passage(1, page_start=7, page_end=8).location.endswith("pp. 7–8")

def test_source_ref_order_matches_the_prompt_numbering():
    passages = [_passage(1, chunk_id="a"), _passage(2, chunk_id="b")]
    refs = [p.as_source_ref() for p in passages]
    assert [r.chunk_id for r in refs] == ["a", "b"]

def test_the_cited_quote_is_the_parsed_passage_itself():
    passage = _passage(1, text="The Group employed 21,000 FTE at year-end.")
    assert passage.as_source_ref().quote == "The Group employed 21,000 FTE at year-end."

# --------------------------------------------------------------------------
# Prompt construction
# --------------------------------------------------------------------------
def test_the_prompt_contains_the_passages_and_the_question():
    retrieval = Retrieval(passages=[_passage(1)], plan=QueryPlan())
    messages = build_messages(retrieval, "how many staff?", [])
    body = messages[-1].content
    assert "Passage 1 text." in body
    assert "how many staff?" in body

def test_an_empty_retrieval_switches_to_the_abstention_prompt():
    retrieval = Retrieval(passages=[], plan=QueryPlan())
    messages = build_messages(retrieval, "how many staff?", [])
    assert "No passages matched" in messages[0].content
    assert "never state a figure" in messages[0].content.lower()

def test_an_empty_retrieval_explains_the_scope_that_was_applied():
    retrieval = Retrieval(passages=[], plan=QueryPlan(fiscal_years=[2024], companies=["Unilever"]))
    body = build_messages(retrieval, "how many staff?", []).pop().content
    assert "Unilever" in body
    assert "2024" in body

def test_history_is_replayed_but_markers_are_stripped():
    history = [
        _message("user", "how many staff?"),
        _message("assistant", "They employed 21,000 [^c1]."),
    ]
    messages = build_messages(Retrieval([_passage(1)], QueryPlan()), "and in 2024?", history)
    replayed = [m.content for m in messages[1:-1]]
    assert any("They employed 21,000" in c for c in replayed)
    assert not any("[^c1]" in c for c in replayed)

def test_the_pending_question_is_not_replayed_twice():
    history = [_message("user", "how many staff?")]
    messages = build_messages(Retrieval([_passage(1)], QueryPlan()), "how many staff?", history)
    assert sum(1 for m in messages if "how many staff?" in m.content) == 1

async def _seed(company: str, year: int) -> None:
    import uuid

    from app.db import Document as DocumentRow
    from app.db import session_scope

    async with session_scope() as db:
        db.add(
            DocumentRow(
                id=f"doc_{uuid.uuid4().hex[:12]}",
                content_sha256=uuid.uuid4().hex * 2,
                filename=f"{company}-{year}.pdf",
                company=company,
                fiscal_year=year,
                status="ready",
            )
        )

async def test_the_ui_filter_beats_the_question():

    from app.rag.planner import plan

    await _seed("ABN AMRO Bank", 2024)
    await _seed("ABN AMRO Bank", 2025)

    resolved = await plan("how many staff in 2024?", ChatScope(fiscal_years=[2025]))
    assert resolved.fiscal_years == [2025]
    assert resolved.source == "ui"

async def test_the_question_fills_a_dimension_the_ui_left_open():
    from app.rag.planner import plan

    await _seed("ABN AMRO Bank", 2024)
    await _seed("Unilever", 2024)

    resolved = await plan("how many staff in 2024?", ChatScope(companies=["Unilever"]))
    assert resolved.companies == ["Unilever"]
    assert resolved.fiscal_years == [2024]
    assert resolved.source == "ui+question"

async def test_an_unscoped_question_searches_everything():
    from app.rag.planner import plan

    await _seed("ABN AMRO Bank", 2025)

    resolved = await plan("what does the report say about risk?", None)
    assert not resolved.is_scoped
    assert resolved.source == "none"
