"""The extraction validation gate and the primary-FTE rule."""
from __future__ import annotations

from dataclasses import dataclass, field

from app.extract.extractor import extract_from_chunk
from app.extract.runner import mark_primary
from app.extract.schemas import FteFinding, FteFindings

@dataclass
class FakeChunk:
    id: str = "chunk-1"
    text: str = ""
    heading_path: list[str] = field(default_factory=list)
    page_start: int = 1
    page_map: list[list[int]] = field(default_factory=list)
    ordinal: int = 0
    bbox: list[float] | None = None

@dataclass
class FakeFte:
    """Mirrors the columns `mark_primary` actually reads."""

    measure: str = "headcount"
    scope: str = "group"
    basis: str = "year_end"
    employment_type: str = "internal"
    confidence: str = "high"
    value_numeric: float | None = 100.0
    segment_label: str | None = None
    heading_path: list[str] = field(default_factory=list)
    is_primary: bool = False

class StubLLM:
    def __init__(self, result):
        self.result = result
        self.prompts: list[str] = []

    def with_structured_output(self, schema):  # noqa: ARG002 - shape only
        return self

    async def ainvoke(self, messages):
        self.prompts.append(messages[-1].content)
        return self.result

async def _extract(chunk: FakeChunk, findings: FteFindings):
    return await extract_from_chunk(
        StubLLM(findings),
        chunk=chunk,
        system="s",
        schema=FteFindings,
        value_field="value_verbatim",
    )

async def test_a_sub_population_count_is_labelled_as_one():
    """"147 colleagues with disabilities" was stored as the group headcount."""
    source = (
        "For example, we employed 147 colleagues with occupational disabilities last year, "
        "falling short of the target."
    )
    outcome = await _extract(
        FakeChunk(text=source),
        FteFindings(
            findings=[
                FteFinding(
                    value_verbatim="147",
                    quote="we employed 147 colleagues with occupational disabilities last year",
                    measure="sub_population",
                    population_label="colleagues with occupational disabilities",
                    scope="group",
                )
            ]
        ),
    )

    assert len(outcome.findings) == 1
    assert outcome.findings[0].payload.measure == "sub_population"


async def test_a_planned_reduction_is_kept_but_not_a_headcount():
    """"reduction of 5,200 FTEs by 2028" is a real disclosure, not a count."""
    source = (
        "The plan includes a net reduction of the workforce by 5,200 full-time equivalents "
        "(FTEs) by 2028 compared with 2024."
    )
    outcome = await _extract(
        FakeChunk(text=source),
        FteFindings(
            findings=[
                FteFinding(
                    value_verbatim="5,200",
                    quote="a net reduction of the workforce by 5,200 full-time equivalents",
                    measure="planned_change",
                    scope="group",
                )
            ]
        ),
    )

    assert len(outcome.findings) == 1, "the disclosure must be captured, not dropped"
    assert outcome.findings[0].payload.measure == "planned_change"

async def test_a_padded_value_is_salvaged_rather_than_dropped():
    """Regression: "21,976 total number of internal employees in 2024" was lost."""
    source = "21,976 total number of internal employees in 2024"
    outcome = await _extract(
        FakeChunk(text=source),
        FteFindings(
            findings=[
                FteFinding(
                    value_verbatim="21,976 total number of internal employees in 2024",
                    quote=source,
                    measure="headcount",
                    scope="group",
                )
            ]
        ),
    )

    assert len(outcome.findings) == 1
    assert outcome.findings[0].payload.value_verbatim == "21,976"
    assert outcome.rejected == {"value_salvaged": 1}

async def test_a_year_inside_the_clause_is_not_mistaken_for_the_figure():
    """"in 2024" is context. Salvaging 2024 as a headcount would be incorrect"""
    source = "employed 21,976 people in 2024"
    outcome = await _extract(
        FakeChunk(text=source),
        FteFindings(
            findings=[
                FteFinding(
                    value_verbatim="21,976 people in 2024", quote=source, measure="headcount"
                )
            ]
        ),
    )

    assert outcome.findings[0].payload.value_verbatim == "21,976"

async def test_an_ambiguous_padded_value_is_still_dropped():
    """Two candidate figures — guessing which is the datapoint is incorrect."""
    source = "internal employees rose from 21,976 to 23,126 over the year"
    outcome = await _extract(
        FakeChunk(text=source),
        FteFindings(
            findings=[FteFinding(value_verbatim="rose from 21,976 to 23,126", quote=source)]
        ),
    )

    assert outcome.findings == []
    assert outcome.rejected == {"value_not_a_figure": 1}

async def test_a_sentence_with_no_figure_at_all_is_dropped():
    source = "Our people are our greatest asset."
    outcome = await _extract(
        FakeChunk(text=source),
        FteFindings(findings=[FteFinding(value_verbatim="our greatest asset", quote=source)]),
    )

    assert outcome.findings == []

def test_only_a_headcount_can_be_primary():
    rows = [
        FakeFte(measure="sub_population", value_numeric=147),
        FakeFte(measure="planned_change", value_numeric=5200),
        FakeFte(measure="headcount", value_numeric=23126),
    ]
    mark_primary(rows)
    assert [r.is_primary for r in rows] == [False, False, True]


def test_nothing_is_primary_when_no_headcount_was_found():
    rows = [FakeFte(measure="sub_population"), FakeFte(measure="planned_change")]
    mark_primary(rows)
    assert not any(r.is_primary for r in rows)

def test_a_segment_headcount_does_not_win_over_the_group():
    rows = [
        FakeFte(measure="headcount", scope="segment", value_numeric=10853),
        FakeFte(measure="headcount", scope="group", value_numeric=23126),
    ]
    mark_primary(rows)
    assert [r.is_primary for r in rows] == [False, True]

def test_exactly_one_row_is_ever_primary():
    rows = [FakeFte(value_numeric=n) for n in (23126, 21976, 20000)]
    mark_primary(rows)
    assert sum(r.is_primary for r in rows) == 1

def test_marking_primary_clears_a_previous_run():
    rows = [FakeFte(measure="sub_population", is_primary=True)]
    mark_primary(rows)
    assert not rows[0].is_primary

async def test_one_failed_passage_does_not_lose_the_others():
    from app.extract.runner import _run_kind

    class FlakyLLM(StubLLM):
        def __init__(self, result):
            super().__init__(result)
            self.calls = 0

        async def ainvoke(self, messages):
            self.calls += 1
            if self.calls == 2:
                raise TimeoutError("request timed out")
            return self.result

    @dataclass
    class FakeCandidate:
        chunk: FakeChunk
        score: float = 1.0
        reason: str = "lexical"

    source = "The Group employed 23,126 internal employees at year-end."
    finding = FteFinding(
        value_verbatim="23,126",
        quote="The Group employed 23,126 internal employees at year-end",
        measure="headcount",
        scope="group",
    )
    candidates = [FakeCandidate(chunk=FakeChunk(id=f"c{i}", text=source)) for i in range(3)]

    from app.extract.runner import ExtractionResult

    result = ExtractionResult(document_id="doc-1")

    async def report(detail, pct):
        return None

    rows = await _run_kind(
        FlakyLLM(FteFindings(findings=[finding])),
        candidates,
        kind="fte",
        system="s",
        schema=FteFindings,
        value_field="value_verbatim",
        result=result,
        build=lambda c, f: f.payload.value_verbatim,
        report=report,
        progress_base=0.0,
    )

    assert rows == ["23,126", "23,126"], "the two healthy passages must survive"
    assert result.rejected["passage_failed"] == 1

def test_a_segment_heading_overrides_a_group_label():
    segment = FakeFte(value_numeric=10853, heading_path=["Group Functions"])
    group = FakeFte(value_numeric=23126, heading_path=["Total bank"])

    mark_primary([segment, group])
    assert group.is_primary and not segment.is_primary

def test_a_named_segment_cannot_be_the_group_figure():
    """"Personal & Business Banking" and "the whole group" cannot both be true."""
    labelled = FakeFte(value_numeric=99999, segment_label="Personal & Business Banking")
    group = FakeFte(value_numeric=23126)

    mark_primary([labelled, group])
    assert group.is_primary and not labelled.is_primary

def test_same_target_different_sentences_get_different_ids():
    from app.extract.runner import _row_id

    identity = "net-zero economy|2050||energy"
    first = _row_id(
        "chunk-1", "target", identity, "We support the transition to a net-zero economy by 2050."
    )
    second = _row_id(
        "chunk-1", "target", identity, "Our portfolio aligns with the Paris Agreement by 2050."
    )

    assert first != second

def test_the_same_finding_still_gets_a_stable_id():
    from app.extract.runner import _row_id

    args = (
        "chunk-1",
        "target",
        "emissions|2030|-70%|scope1",
        "We will cut emissions by 70% by 2030.",
    )
    assert _row_id(*args) == _row_id(*args)

def test_row_ids_differ_across_chunks():
    from app.extract.runner import _row_id

    identity, quote = "emissions|2030|-70%|scope1", "We will cut emissions by 70% by 2030."
    assert _row_id("chunk-1", "target", identity, quote) != _row_id(
        "chunk-2", "target", identity, quote
    )

def test_duplicate_rows_are_dropped_rather_than_failing_the_insert():
    """One duplicate must not discard every other row in the transaction."""
    from app.extract.runner import _unique_by_id

    @dataclass
    class Row:
        id: str
        chunk_id: str = "chunk-1"

    rows = [Row("a"), Row("b"), Row("a"), Row("c")]
    assert [r.id for r in _unique_by_id(rows)] == ["a", "b", "c"]

def test_unique_by_id_preserves_order():
    from app.extract.runner import _unique_by_id

    @dataclass
    class Row:
        id: str
        chunk_id: str = "chunk-1"

    rows = [Row(str(i)) for i in range(5)]
    assert [r.id for r in _unique_by_id(rows)] == ["0", "1", "2", "3", "4"]
