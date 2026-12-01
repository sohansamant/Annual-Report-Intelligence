"""Pre-extracted datapoint schemas."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from app.schemas.common import Confidence, SourceRef

PRIMARY_FTE_RULE = "group scope, year-end, internal employees"


class FTEDatapoint(BaseModel):
    id: str
    document_id: str
    company: str
    fiscal_year: int

    value_verbatim: str  # exactly as printed, e.g. "103,000"
    value_numeric: float | None = None  # for sorting only — never displayed as the answer
    measure: Literal["headcount", "sub_population", "planned_change", "unknown"] = "unknown"
    population_label: str | None = None
    basis: Literal["year_end", "average", "unknown"] = "unknown"
    scope: Literal["group", "segment", "region", "unknown"] = "unknown"
    segment_label: str | None = None
    employment_type: Literal["internal", "external", "total", "unknown"] = "unknown"
    as_of_date: str | None = None
    is_primary: bool = False
    confidence: Confidence = "medium"
    verified: bool = True
    source: SourceRef


class SustainabilityTarget(BaseModel):
    id: str
    document_id: str
    company: str
    fiscal_year: int

    metric: str
    metric_category: Literal[
        "scope1", "scope2", "scope3", "energy", "water", "waste", "diversity", "other"
    ] = "other"
    target_value_verbatim: str | None = None
    target_value_numeric: float | None = None
    unit: str | None = None
    direction: Literal["reduce", "increase", "maintain", "net_zero"] = "reduce"
    baseline_year: int | None = None
    baseline_value_verbatim: str | None = None
    target_year: int | None = None
    scope_boundary: str | None = None
    status_verbatim: str | None = None

    confidence: Confidence = "medium"
    verified: bool = True
    source: SourceRef


class DocumentExtractions(BaseModel):
    document_id: str
    company: str
    fiscal_year: int
    fte: list[FTEDatapoint]
    sustainability_targets: list[SustainabilityTarget]
    primary_fte_rule: str = PRIMARY_FTE_RULE
    extraction_version: str = ""
    rejected_findings: int = 0


class ExtractionRunResponse(BaseModel):
    document_id: str
    fte: int
    sustainability_targets: int
    rejected: int
    candidates_examined: int
    seconds: float


class ExtractionRules(BaseModel):
    """The disambiguation rules, exposed so the UI can display them verbatim."""

    primary_fte_rule: str
    primary_fte_note: str
    verbatim_rule: str
