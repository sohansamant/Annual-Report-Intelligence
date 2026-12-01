"""What the extractor asks the model to produce."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

FteBasis = Literal["year_end", "average", "unknown"]
FteMeasure = Literal["headcount", "sub_population", "planned_change", "unknown"]
FteScope = Literal["group", "segment", "region", "unknown"]
EmploymentType = Literal["internal", "external", "total", "unknown"]
MetricCategory = Literal[
    "scope1", "scope2", "scope3", "energy", "water", "waste", "diversity", "other"
]
Direction = Literal["reduce", "increase", "maintain", "net_zero"]


class FteFinding(BaseModel):
    """One employee-count disclosure as the model read it."""

    value_verbatim: str = Field(description="The number exactly as printed, e.g. '128,000'")
    measure: FteMeasure = Field(
        default="unknown",
        description=(
            "headcount = how many people are employed; sub_population = a count "
            "of a subset such as employees with disabilities; planned_change = a "
            "future increase or reduction, not a current count"
        ),
    )
    population_label: str | None = Field(
        default=None,
        description=(
            "Which subset is counted, when measure is sub_population — "
            "e.g. 'employees with disabilities', 'women in senior management'"
        ),
    )
    quote: str = Field(
        description=(
            "The complete sentence or table row containing the number, copied "
            "character for character from the passage"
        )
    )
    basis: FteBasis = Field(
        default="unknown",
        description="year_end if measured at a balance-sheet date, average if an annual average",
    )
    scope: FteScope = Field(
        default="unknown", description="group for the whole company, segment or region otherwise"
    )
    segment_label: str | None = Field(
        default=None, description="Name of the segment or region when scope is not group"
    )
    employment_type: EmploymentType = Field(
        default="unknown",
        description="internal for employees, external for contractors, total for both combined",
    )
    period_label: str | None = Field(
        default=None,
        description="The period or date the figure is stated for, e.g. '31 December 2024'",
    )


class FteFindings(BaseModel):
    findings: list[FteFinding] = Field(default_factory=list)


class SustainabilityFinding(BaseModel):
    """One sustainability commitment as the model read it."""

    metric: str = Field(description="What is being targeted, e.g. 'Scope 1 and 2 GHG emissions'")
    quote: str = Field(
        description=(
            "The complete sentence stating the target, copied character for "
            "character from the passage"
        )
    )
    metric_category: MetricCategory = "other"
    target_value_verbatim: str | None = Field(
        default=None, description="The target figure exactly as printed, e.g. '100%' or '-70%'"
    )
    unit: str | None = Field(default=None, description="e.g. '%', 'tCO2e', 'm3'")
    direction: Direction = "reduce"
    baseline_year: int | None = None
    baseline_value_verbatim: str | None = None
    target_year: int | None = Field(default=None, description="The year the target is to be met")
    scope_boundary: str | None = Field(
        default=None, description="What the target covers, e.g. 'own operations', 'value chain'"
    )
    status_verbatim: str | None = Field(
        default=None, description="Reported progress against the target, as printed"
    )


class SustainabilityFindings(BaseModel):
    findings: list[SustainabilityFinding] = Field(default_factory=list)


RejectReason = Literal[
    "quote_not_in_source",
    "value_not_a_figure",
    "value_not_in_quote",
    "empty_value",
    "duplicate",
    "value_dropped",
]
