from __future__ import annotations
import logging
import re
from dataclasses import dataclass, field

from sqlalchemy import select

from app import observability
from app.db import Document as DocumentRow
from app.db import session_scope
from app.schemas import ChatScope

logger = logging.getLogger(__name__)

#: Bounded by non-digits rather than word boundaries, so "FY2024" and
#: "report_2024" match as readily as "in 2024".
_YEAR_RE = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")

#: Words that appear in a company's stored name but carry no identity
_WEAK_TOKENS = frozenset({"bank", "group", "plc", "nv", "sa", "ag", "holding", "holdings", "the"})

@dataclass(slots=True)
class Corpus:
    companies: list[str] = field(default_factory=list)
    fiscal_years: list[int] = field(default_factory=list)


@dataclass(slots=True)
class QueryPlan:
    companies: list[str] = field(default_factory=list)
    fiscal_years: list[int] = field(default_factory=list)
    source: str = "none"

    @property
    def is_scoped(self) -> bool:
        return bool(self.companies or self.fiscal_years)

    def as_chat_scope(self) -> ChatScope:
        return ChatScope(companies=self.companies, fiscal_years=self.fiscal_years)

async def load_corpus() -> Corpus:
    """Retrives companies and years currently indexed."""
    async with session_scope() as db:
        rows = (
            await db.execute(
                select(DocumentRow.company, DocumentRow.fiscal_year).where(
                    DocumentRow.status == "ready"
                )
            )
        ).all()

    companies = sorted({company for company, _ in rows})
    years = sorted({year for _, year in rows})
    return Corpus(companies=companies, fiscal_years=years)


def years_in(question: str, known: list[int]) -> list[int]:
    mentioned = {int(m.group()) for m in _YEAR_RE.finditer(question)}
    return sorted(mentioned & set(known))

def companies_in(question: str, known: list[str]) -> list[str]:
    lowered = question.lower()
    hits: list[str] = []

    for company in known:
        tokens = [t for t in re.split(r"[\s\-_.]+", company.lower()) if t]
        strong = [t for t in tokens if t not in _WEAK_TOKENS and len(t) > 2]
        if not strong:
            continue
        if all(re.search(rf"\b{re.escape(token)}\b", lowered) for token in strong):
            hits.append(company)

    return hits


async def plan(question: str, ui_scope: ChatScope | None = None) -> QueryPlan:
    """Resolve the scope for the question."""

    with observability.span(
        "plan",
        input={
            "question": question,
            "ui_companies": list(ui_scope.companies) if ui_scope else [],
            "ui_fiscal_years": list(ui_scope.fiscal_years) if ui_scope else [],
        },
    ) as trace:
        corpus = await load_corpus()

        ui_companies = list(ui_scope.companies) if ui_scope else []
        ui_years = list(ui_scope.fiscal_years) if ui_scope else []

        companies = ui_companies or companies_in(question, corpus.companies)
        years = ui_years or years_in(question, corpus.fiscal_years)

        from_ui = bool(ui_companies) or bool(ui_years)
        from_question = (not ui_companies and bool(companies)) or (not ui_years and bool(years))
        source = {
            (True, True): "ui+question",
            (True, False): "ui",
            (False, True): "question",
            (False, False): "none",
        }[(from_ui, from_question)]

        resolved = QueryPlan(companies=companies, fiscal_years=years, source=source)
        trace.update(
            output={
                "companies": resolved.companies,
                "fiscal_years": resolved.fiscal_years,
                "source": resolved.source,
                "scoped": resolved.is_scoped,
            },
            indexed_companies=corpus.companies,
            indexed_fiscal_years=corpus.fiscal_years,
        )

        if resolved.is_scoped:
            logger.info(
                "Scoped to companies=%s years=%s (%s)",
                resolved.companies,
                resolved.fiscal_years,
                resolved.source,
            )
        return resolved
